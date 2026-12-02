"""One bot: perception with reaction delay, human aim, decisions, Halo combat habits."""
import dataclasses
import functools
import math
import random
import time
from dataclasses import dataclass

from .core import Vec, Action, dist, angles_to, wrap, eye, CROUCH_HEAD, CROUCH_CHEST
from .equipment import Kit, game_of, hold_bit
from .profiles import HANDS
from . import profiles
from .terrain import MAX_DROP, MAX_RISE, ROUTE_JUMP, ROUTE_CROUCH, EYE, CHEST, FieldBudget, OPT_FIELDS
from .terrain import opt_state as termod_opt_state   # (custom, Nov 23: per thread, brain/threads.py)
from .terrain import VLOCK                            # (custom, Nov 23: the vehicle ground, brain/threads.py)
from . import vehicles
from . import anticipate
from . import odds as odds_model
from . import nade
from . import noble          # (custom, Nov 20) Noble, the testing bot: its tune, shot learning, winning spots
from . import noble_habits   # (custom, Nov 22) Noble: pre-aim, each person's habits, dodges, team focus
from . import banshee_miss   # (custom, Nov 26) DMR shots at a Banshee's pilot may go wide, by tier and its flips
from . import goose_rules    # (custom, Nov 27) Mongooses only for the objective; the bail drives away first

FOV_HALF = math.radians(35)      # CE default 70 degree horizontal FOV
PERIPHERAL_HALF = math.radians(55)  # noticed later, at the edge of attention
SIGHT_RANGE = 80.0
# (custom, Nov 19) s: a man being noticed (Perception.pending) may drop out of sight this long, in view, and the notice
# goes on (a head over a ledge, a chest flickering behind it); longer, or through active camo, it starts again
NOTICE_GAP = 0.4
RADAR_RANGE = 25.0               # CE motion tracker, world units
RADAR_TRACK_GAP = 0.5            # s: a tracker dot unseen longer than this starts a new heading (Perception.radar_heading)
# (lo, hi) world units (1 = 10 ft) the weapon wins at: past hi the bot closes in, under lo it backs off (and
# switches if it can). Guide 01 bands: Short under 4, Medium 4-10, Long 10-20. Automatics and close-quarters
# weapons have no lo: they want the man close (guide 03: "spray plus melee at Short band"); precision rifles
# back off only at arm's length; a shotgun, sword or hammer must get within its reach to do anything
WEAPON_RANGE = {"pistol": (1.5, 30.0), "assault_rifle": (0.0, 5.0), "sniper": (8.0, 80.0),
                "rockets": (2.5, 35.0), "fuelrod": (2.5, 30.0), "plasma_pistol": (0.0, 10.0),
                "plasma_rifle": (0.0, 6.0), "needler": (0.0, 8.0), "shotgun": (0.0, 1.8),
                "flamethrower": (0.0, 2.0),
                # Halo 2
                "battle_rifle": (1.5, 35.0), "smg": (0.0, 4.0), "magnum": (0.0, 15.0), "sword": (0.0, 1.6),
                "brute_shot": (2.0, 25.0), "covenant_carbine": (1.5, 35.0), "beam_rifle": (8.0, 80.0),
                "brute_plasma_rifle": (0.0, 5.0), "sentinel_beam": (0.0, 5.0),
                # Halo 3
                "spartan_laser": (3.0, 70.0), "missile_pod": (2.5, 30.0), "excavator": (0.0, 1.2),
                "gravity_hammer": (0.0, 1.0), "spike_rifle": (0.0, 4.0),
                # Halo: Reach
                "dmr": (1.5, 40.0), "needle_rifle": (1.5, 35.0), "focus_rifle": (6.0, 60.0),
                "grenade_launcher": (2.0, 30.0), "plasma_launcher": (2.5, 35.0), "concussion_rifle": (1.5, 25.0),
                "plasma_repeater": (0.0, 6.0),
                # Halo 4 (H2A uses the Halo 2 names)
                "lightrifle": (1.5, 45.0), "binary_rifle": (8.0, 80.0), "railgun": (2.5, 40.0),
                "incineration_cannon": (3.0, 25.0), "scattershot": (0.0, 2.0), "lmg": (0.0, 7.0),
                "sticky_detonator": (2.0, 25.0), "boltshot": (0.0, 8.0)}
# Range classes: how good each gun is in each band, 0..1. Bands in world units (1 = 10 ft, guide 01): Short under 4,
# Medium 4-10, Long 10-20, Extreme past 20. A loadout is worth the best gun it has in each band (loadout_value);
# spikers, needlers and plasma pistols add nothing to an AR, a BR adds Medium and Long. Guns not listed: from
# WEAPON_RANGE
BAND_EDGES = (4.0, 10.0, 20.0)
BAND_WEIGHT = (0.3, 0.35, 0.25, 0.1)   # ponytail: one weighting for every map; per map from its fight distances if needed
BANDS = {
    # Halo CE
    "pistol": (0.8, 1.0, 1.0, 0.6), "assault_rifle": (1.0, 0.6, 0.1, 0.0), "sniper": (0.2, 0.6, 1.0, 1.0),
    "rockets": (0.4, 1.0, 0.7, 0.3), "fuelrod": (0.4, 0.9, 0.6, 0.2), "plasma_pistol": (0.7, 0.5, 0.1, 0.0),
    "plasma_rifle": (0.9, 0.5, 0.1, 0.0), "needler": (0.7, 0.6, 0.1, 0.0), "shotgun": (1.0, 0.2, 0.0, 0.0),
    "flamethrower": (0.9, 0.0, 0.0, 0.0),
    # Halo 2
    "battle_rifle": (0.7, 1.0, 1.0, 0.4), "smg": (0.9, 0.4, 0.05, 0.0), "magnum": (0.5, 0.5, 0.2, 0.0),
    "sword": (1.0, 0.3, 0.0, 0.0), "brute_shot": (0.5, 0.9, 0.4, 0.1), "covenant_carbine": (0.6, 1.0, 1.0, 0.5),
    "beam_rifle": (0.2, 0.6, 1.0, 1.0), "brute_plasma_rifle": (0.9, 0.4, 0.1, 0.0), "sentinel_beam": (0.8, 0.5, 0.1, 0.0),
    # Halo 3
    "spartan_laser": (0.4, 1.0, 1.0, 1.0), "missile_pod": (0.3, 0.8, 0.6, 0.3), "excavator": (1.0, 0.2, 0.0, 0.0),
    "gravity_hammer": (1.0, 0.2, 0.0, 0.0), "spike_rifle": (0.8, 0.4, 0.05, 0.0),
    # Halo: Reach
    "dmr": (0.6, 1.0, 1.0, 0.7), "needle_rifle": (0.6, 1.0, 0.9, 0.5), "focus_rifle": (0.1, 1.0, 1.0, 1.0),
    # (custom, Nov 12: the Grenade Launcher's and Concussion Rifle's Short and Medium 1.0, were 0.4 / 0.9 and 0.6 / 0.8,
    # and their ranks up, RANK_GAME. The owner: "I do want every weapon to pretty much outweigh the ar combo". Before,
    # from DMR + AR or BR + AR they added -0.06 to -0.09 and were never picked up)
    "grenade_launcher": (1.0, 1.0, 0.4, 0.1), "plasma_launcher": (0.3, 0.9, 0.7, 0.3), "concussion_rifle": (1.0, 1.0, 0.3, 0.05),
    "plasma_repeater": (0.9, 0.7, 0.2, 0.0),
    # Halo 4
    "lightrifle": (0.6, 1.0, 1.0, 0.7), "binary_rifle": (0.2, 0.6, 1.0, 1.0), "railgun": (0.6, 1.0, 0.7, 0.3),
    "incineration_cannon": (0.6, 1.0, 0.5, 0.1), "scattershot": (1.0, 0.2, 0.0, 0.0), "lmg": (0.9, 0.7, 0.3, 0.0),
    # (custom, Nov 9: the Boltshot's Short 0.8 -> 0.6, the owner's call. At 0.8 a loose shotgun or Scattershot added
    # 0.06 to a BR + Boltshot loadout, under UPGRADE_GAIN 0.08: never picked up. At 0.6 the BR's 0.7 is the loadout's best
    # Short: the shotgun, Scattershot and AR add 0.09; and a loaded BR stays in hand at 2 u, 3.7 to the Boltshot's 4.6)
    "sticky_detonator": (0.4, 0.9, 0.5, 0.1), "boltshot": (0.6, 0.4, 0.05, 0.0)}


# the same gun name, another game's gun: Reach's and Halo 4's magnum kills in 5-6 shots (guide 03), Halo 2 / 3's does not
BANDS_GAME = {"reach": {"magnum": (0.8, 0.8, 0.4, 0.1), "assault_rifle": (0.8, 0.6, 0.1, 0.0)},
              "h4": {"magnum": (0.8, 0.8, 0.4, 0.1)}}


# (custom, Nov 23, the owner on making the bots run "as fast and efficiently as possible according to their own
# attributes": "Yes both" (a speed benchmark and per-tier budgets); his tiers' order assumed Demon and Noble first,
# Mythic next) each tier's thinking budget (tier_budget): the fresh route fields its optional tactics may build in a think
# (optional_search), and once the brain's pass is PASS_LATE_MS in (PASS_CLOCK, set by tools/live_bots.py each pass),
# fewer: Demon and Noble never lose theirs, Mythic keeps one, the rest skip their optional tactics for that think (the
# tactic's default). Aiming, shooting and walking are never cut. A pass on time is as before for every tier but Demon
# and Noble, who get one field more
PASS_CLOCK = [None]          # time.perf_counter() at the current pass's start; None: not timed (sims, tests)
PASS_LATE_MS = 60.0
TOP_OPT_FIELDS = 4           # Demon's and Noble's fields a think (OPT_FIELDS: everyone else's)


def pass_late(now_perf=None):
    """Is the brain's current pass PASS_LATE_MS in already (PASS_CLOCK)?"""
    t0 = PASS_CLOCK[0]
    if t0 is None:
        return False
    return ((now_perf if now_perf is not None else time.perf_counter()) - t0) * 1000.0 > PASS_LATE_MS


def tier_budget(prof, late):
    """(fresh route fields its optional tactics may build this think, skip them this think) for a bot of prof."""
    if profiles.fixed_demon(prof):                     # (Noble is a Demon under its own label: fixed_noble)
        return TOP_OPT_FIELDS, False
    if profiles.fixed_mythic(prof):
        return (1 if late else OPT_FIELDS), False
    return (0, True) if late else (OPT_FIELDS, False)


def optional_search(default):
    """(custom, Nov 22) A tactic whose route searches may wait: inside it Terrain._field builds at most OPT_FIELDS fresh
    fields a think (Bot.think resets the count); past that the tactic stops (FieldBudget) and returns default (a value,
    or a function of the same arguments), and the next think goes on with the fields already built (cached). The bot's
    own walk (nav) is never capped. Live, single thinks of 400-800 ms built 15-28 fresh fields each in pre-nades,
    break-offs, cover and guesses, and froze every bot for that long. Only the outermost capped tactic catches it."""
    def wrap(fn):
        @functools.wraps(fn)
        def run(s, *a, **k):
            try:
                s.T()
            except Exception:
                return fn(s, *a, **k)
            d = termod_opt_state()        # (custom, Nov 23: this thread's think's budget, terrain.opt_state)
            if getattr(s, "skip_optional", False) and not d["depth"]:
                # (custom, Nov 23) its tier's budget says not this think (tier_budget): the tactic's default
                s.note(f"{fn.__name__}: skipped, the update is late (its tier's budget)")
                return default(s, *a, **k) if callable(default) else default
            d["depth"] += 1
            try:
                return fn(s, *a, **k)
            except FieldBudget:
                if d["depth"] > 1:
                    raise
                s.capped = getattr(s, "capped", 0) + 1
                s.note(f"{fn.__name__}: route searches for this update spent, again next update")
                return default(s, *a, **k) if callable(default) else default
            finally:
                d["depth"] -= 1
        return run
    return wrap


def band(d):
    """0 Short, 1 Medium, 2 Long, 3 Extreme."""
    return sum(d >= e for e in BAND_EDGES)


def proficiency(w, d=None, game=None):
    """A gun's band row, or its proficiency at distance d. Unlisted guns: 1 in the bands WEAPON_RANGE covers, else 0.2."""
    row = BANDS_GAME.get(game, {}).get(w) or BANDS.get(w)
    if row is None:
        lo, hi = WEAPON_RANGE.get(w, (5.0, 25.0))
        mids = (2.0, 7.0, 15.0, 30.0)
        row = tuple(1.0 if lo <= m <= hi else 0.2 for m in mids)
    return row if d is None else row[band(d)]


def loadout_value(guns, rank, game=None):
    """What a set of guns is worth: each band's best gun, weighted, plus a power weapon's pull (rank above 3.5: the
    sniper, sword, laser, rockets), rank(w) the game's own ranking. A power weapon covers its bands at half: it runs
    dry in a few shots, so the BR stays beside the laser and the AR goes."""
    guns = [w for w in guns if w not in ("none", "unknown", "flag", "ball")]
    if not guns:
        return 0.0
    cover = sum(BAND_WEIGHT[b] * max(proficiency(w, game=game)[b] * (0.5 if rank(w) >= 4.0 else 1.0) for w in guns)
                for b in range(4))
    return cover + 0.4 * max(0.0, max(rank(w) for w in guns) - 3.5)


VEHICLE_TRIP = 35.0          # goals farther than this make a free vehicle nearby worth taking (brain/vehicles.py)
GROUND_RISE = 15.0           # u: a goal this far over the bot is no trip for a ground vehicle (Spire's core, 37 u up)
GETAWAY_PARK_R = 3.0         # u: the getaway ride parks this near its spot (director.vehicle_jobs)
RIDE_OUT_R = 10.0            # a rider this near his objective gets out (a runner at their flag: director.vehicle_jobs taxi)
LANDED_OUT_H = 1.5           # u: ... but out of an aircraft only once it is down this low over the floor under it
# (custom, Nov 18) in a gravity lift's column middle this long and not lifted: no lift there (a layout without it, one
# off in this mode). Damnation Anniversary has no short lift: three bots stood in its spot 105-157 s, every 12 s the
# ride over and run again (ride_lift); a working lift lifts at once (its tall one: 0.5 u up the tick a bot was in).
# Every take-off into that column is then left for LIFT_DEAD_BAN s (jump_blocked)
LIFT_DEAD_S, LIFT_DEAD_BAN = 3.0, 300.0
# (custom, Nov 18) the lift chance (Bot.lift_detour). The owner: "CAn we just make it to where the bots take the lifts
# more? Like add a scoring chance ... Ive never seen them ever use one". The nav takes a lift only when it is the
# cheapest way (Damnation Anniversary 20261118-172112: 5 rides of its tall lift in 4 minutes, six bots). A trip to a goal
# LIFT_UP+ u over the bot rolls LIFT_P once (a goal within LIFT_GOAL_R keeps the roll for LIFT_ROLL_S s); won, it walks
# to the take-off of the gravity lift ride that is cheapest overall, within LIFT_REACH of the bot, when that way costs at
# most LIFT_DETOUR (or LIFT_DETOUR_SHARE of the trip, the less) more than the nav's and the ride lands it nearer
LIFT_P, LIFT_UP, LIFT_GOAL_R, LIFT_ROLL_S = 0.6, 1.5, 3.0, 10.0
LIFT_REACH, LIFT_DETOUR, LIFT_DETOUR_SHARE, LIFT_MIN_TRIP = 30.0, 15.0, 0.75, 6.0
LIFT_KEEP_S, LIFT_KEEP_GOALS = 10.0, ("fight", "retreat", "hunt")   # (custom, Nov 28) a lift chosen, kept through these
PRESS_ITEM, PRESS_ITEM_R = 0.5, 1.5   # an Invasion core runner's gun on its way more than this off: scaled (keep_role)
NADE_TEAM_R, NADE_LOOK = 4.0, 1.0   # u, s: no grenade with a teammate this near where it goes, now or this soon (nade_clear)
CALLED_WAIT_R = 15.0         # a driver waits (8 s at most) for a teammate called aboard while he is this near (crew_coming)
MONGOOSE_RETRY = 30.0        # finish the objective on foot before choosing another transport trip
# (custom, Nov 25, the owner: "a good rule for mongoose drivers dismounting while getting shot. Too many bots die while
# driving or riding on them") off a Mongoose, driver or passenger, every tier and game, the moment it is hit (the
# perception's hurt_at since it got on) or an enemy it knows of (in view or a tracker dot, MONGOOSE_BAIL_FRESH s old at
# most) is within MONGOOSE_RADAR_R: Reach's motion tracker, 25 m. Not with the objective, nor in a race. Forge World
# 20261125-002025: 33 of 174 bot deaths on one (16 kills from one), an enemy that near 5 s and the first hit 4.5 s
# (medians) before the death
MONGOOSE_RADAR_R, MONGOOSE_BAIL_FRESH = 25.0 / 3.048, 1.0
# (custom, Nov 13) the Wheelman play style (profiles.wheelman): how far it walks for a vehicle of its own pick (Bot.wheel_pick),
# and how often a wedged vehicle of its own is turned another way before it gets out (Bot.drive)
WHEEL_SEEK_R = 60.0
WHEEL_WEDGED_MAX = 3
# (custom, Nov 13, the owner) a tank driver's main gun (Bot.vehicle_pick): a man on foot this near first, then a vehicle
# this near, then the rest by the guide's score
TANK_FOOT_R = 10.0
TANK_VEHICLE_R = 40.0
# (custom, Nov 15, the owner: "make warthogs prioritize shooting other vehicles before infantry. Unless infantry is close
# similar to the tank mechanic") a Warthog's gun (chaingun, gauss, rocket): a man on foot within HOG_FOOT_R first (not the
# rocket gun's), else a vehicle (or a man with a vehicle killer) within HOG_VEHICLE_R, else the rest. The rocket gun
# fights men on foot only with no occupied enemy vehicle it can see within RHOG_VEHICLE_R, and none within RHOG_FOOT_MIN
# (its own splash)
HOG_GUNS = ("warthog", "gauss", "rwarthog")
HOG_FOOT_R, HOG_VEHICLE_R = 10.0, 60.0
# (custom, Nov 20, the owner's F9s on Boneyard 20261120-164229: a gunner "aims straight down even when their reticle in
# the right place", and a Scorpion driver that "didnt shoot at the bot closest to him ... and got jacked") A vehicle's gun
# does not take a man it cannot hit (Bot.gun_reach): one in our own vehicle (a boarder: Partyland's chaingun 65 degrees
# down at the man in his Warthog's seat, 343.6-346 s), nor, for a mounted gun, one further below it than GUN_DEPRESS
# rad from where its shot leaves (a man at the wheels). Normal-aim gunners never went past 0.36 in that match
GUN_DEPRESS = 0.6
# ... a gunner or passenger whose vehicle an enemy boarded gets out to fight him (Bot.drive); a tank driver runs a man on
# foot down within vehicles.BOARD_D instead of backing off (Ascension backed off at full throttle 3.9 u -> 0 and was
# jacked, the cannon never firing, 248-251.7 s)
RHOG_VEHICLE_R, RHOG_FOOT_MIN = 60.0, 6.0
# (custom, Nov 15) s a rider that got out of a parked vehicle nobody drives stays off it (Bot.veh_banned)
PARKED_BAN = 20.0
# (custom, Nov 15, the owner: "make bots fight on the way to a vehicle") every tier walks on to its seat fighting the man
# in view (as on a patrol), but not in its last VEHICLE_FIGHT_LAST u, where it gets in
VEHICLE_FIGHT_LAST = 3.0
# (custom, Nov 13, the owner: Easy moves a lot, no stalling) a roam point with no ROAM_STALL_D u of headway in
# ROAM_STALL_S s is given up for ROAM_BAD_S s, a new one at least ROAM_MIN_D u off (Bot.roam); Easy fights walking on
# to its roam point (Bot.plan; False: it fights as before)
ROAM_STALL_S, ROAM_STALL_D, ROAM_BAD_S, ROAM_MIN_D = 4.0, 2.0, 60.0, 8.0
EASY_FIGHT_MOVING = True
# (custom, Nov 13, the owner, items 1-5) Easy (Bot.easy_mover): within EASY_HUNT_DONE u of a hunt's spot it walks on
# to its roam point; at a post (not a zone or the hill) it circles EASY_LOITER_R u round it with no stops (loiter
# brisk); a goal with no headway is given up after EASY_HEADWAY_S s (others 6); it roams to a zone EASY_ROAM_NEAR u
# or nearer, not the one it came from
EASY_HUNT_DONE, EASY_LOITER_R, EASY_HEADWAY_S, EASY_ROAM_NEAR = 3.0, 6.0, 3.5, 30.0


# projectile speed in world units per second (CE kit tags, tools/ce_projectiles.py: mean of
# initial and final velocity); what a bot leads moving targets with. Hitscan-fast guns default 360.
PROJECTILE_SPEED = {"pistol": 300.0, "assault_rifle": 324.0, "sniper": 1000.0, "shotgun": 120.0,
                    "plasma_pistol": 20.0, "plasma_rifle": 37.0, "needler": 60.0, "rockets": 11.0,   # needles home: aim near
                    "fuelrod": 9.5, "flamethrower": 3.6,
                    # the tanks' main guns, from a skilled player's shots (Avalanche, logs/tmp/owner_rides.py): his
                    # Scorpion led a crossing man 0.00 s under 20 u (232 shots) and 0.15 s at 20-30 u, the Wraith's
                    # mortar 0.13 s at 10-20 u and 0.34 s at 20-30 u (19). As "rockets" (11 u/s) the Scorpion led 2.3 s
                    # at 25 u: "this guy is missing all his scorpion shots"
                    "tank_shell": 170.0, "mortar": 75.0,
                    # Halo 2 / 3 (ponytail: the kits' projectile tags are not read yet; CE-like values)
                    "brute_shot": 20.0, "missile_pod": 15.0, "spike_rifle": 40.0, "brute_plasma_rifle": 37.0}

SPLASH = {"rockets", "fuelrod", "tank_shell", "mortar", "brute_shot", "missile_pod", "grenade_launcher", "plasma_launcher", "concussion_rifle",
          "incineration_cannon", "sticky_detonator"}
# one-at-a-time weapons where a headshot kills an unshielded player (CE pistol and sniper, the
# BR / carbine / magnum / beam rifle later): good players aim them at the head, always in SWAT
PRECISION = {"pistol", "sniper", "battle_rifle", "covenant_carbine", "magnum", "beam_rifle", "dmr", "needle_rifle",
             "lightrifle", "binary_rifle"}
def crouched(p):
    """He is crouched (a player state, or None: not known, standing)."""
    return bool(p is not None and getattr(p, "crouching", False))


ELEPHANT_GAMES = ("h3",)   # (custom, Nov 24) the Elephant's hull and ways in (Sandtrap's model): Halo 3 only


def hull_between(snap, me, e, game=None):
    """(upstream 0.3.0, build 20261112-1632) An Elephant's hull between me's eye and man e: his chest and his head both
    behind it (vehicles.elephant_blocks, his hull_blocks renamed; the Elephant either of them rides left out). (custom,
    Nov 24) Only in ELEPHANT_GAMES, and only Perception.update calls it, after its line is worked out (outside the
    protected precision branches): every other game, and every line with no Elephant across it, as before."""
    if game not in ELEPHANT_GAMES:
        return False
    vs = getattr(snap, "vehicles", None)
    if not vs:
        return False
    skip = tuple(h for h in (getattr(me, "vehicle", -1), getattr(e, "vehicle", -1)) if h not in (None, -1))
    low, high = (CROUCH_CHEST, CROUCH_HEAD) if crouched(e) else (CHEST, EYE)
    a = eye(me)
    return (vehicles.elephant_blocks(vs, a, e.pos + Vec(0, 0, low), skip)
            and vehicles.elephant_blocks(vs, a, e.pos + Vec(0, 0, high), skip))


TREMOR = 0.0025                       # rad: the hand's wobble per tick while tracking a man (Aim.step)
COMMIT_S, COMMIT_WEAK_S = 6.0, 10.0   # a fight lasts until the target dies or is unseen this long (shield down: longer)
# Demon's corner discipline (Bot.corner_plan) and read of where a man went (Bot.guess, brain/anticipate.py)
GUESS_KEEP = 0.4                       # s a guess at one trace is kept before it is worked out again
CORNER_HEALTHY = 0.5                   # shield share at the last sighting over which his break of sight is a bait
CORNER_NEAR = 10.0                     # u: a healthy man ducking out this near is held, not chased round the corner
CORNER_HOLD = (1.2, 2.8)               # s: the angle is held this long (random each time: no timing to learn)
CORNER_STANDOFF = (5.0, 6.5)           # u: held from at least the first off where he would come out, backing to the second
CORNER_SWING_W = 3.5                   # u: the swing comes onto the corner this far to the side of it
CORNER_SWING_S = 2.0                   # s at most for the swing, then the chase
CORNER_CLIMB = 1.0                     # u: a man this far over us with no walkable way up to him nearby is held, not pushed
# shield recharge before Demon has watched its own (Perception.learn_regen): a live Reach Slayer game (Forge World,
# Nov 7) refilled 2.0 s after the last hit, empty to 95% in 1.9 s
REGEN_DELAY, REGEN_RATE = 2.0, 0.5
# Demon after a won fight (Bot.mend_point): into cover until shield and body are back
MEND_SCORE = 2.9     # over objectives, guns, hunts and a new fight in sight (1.5 + 0.4); with decide's 0.2 for the goal in
                     # hand 3.1, under the 3.15+ turn on an unseen shooter or a dot at arm's length
MEND_MAX = 15.0      # s at most
MEND_STALL = 1.5     # s with the body no longer refilling (Reach's health refills only so far): that is full enough
MEND_SEEN_SHIELD = 0.5   # with a man in view, mending waits while our shield is at least this (fight first)
LOS_COVER_KEEP = 0.5     # s a line-of-sight cover spot is kept for the same place and threats (Bot.los_cover)
# Demon a few steps from the power weapon it was sent for (decide's fetch): grab it before a new fight
FETCH_COMMIT_R, FETCH_COMMIT_DZ = 10.0, 2.0   # u flat and up / down from the gun
FETCH_COMMIT_SCORE = 2.95                     # over a committed fight (2.6 + 0.3) and a mend (2.9), under 3.15+ turns
# (custom) Bot.shoot_back: a man in view shooting a fixed Legendary / Demon is fought over its errands
SHOT_BACK_OVER = ("item", "vehicle", "objective", "hold", "patrol")
SHOT_BACK_R, SHOT_BACK_AIM, SHOT_BACK_MARGIN = 40.0, 0.25, 0.4   # u; rad off his view; over the errand (its 0.2 stick + rng)
DEMON_ENGAGE_R = 30.0   # u: (custom) a man in view this near: a Demon fights him on its way (on_way_target) or over
                        # the errands it cannot fight on the way to (DEMON_SIGHT_OVER, shoot_back), not shot
ON_WAY_KINDS = ("item", "hunt")          # walked on while fighting (Bot.on_way_target)
ON_WAY_LAST = 1.5                        # u from the gun: the pickup's last steps, no fighting
# (custom, Nov 10) Halo 4 CTF: the flag carrier holds a magnum (the only Halo that gives him a gun; its read is
# "unknown", 8 rounds a magazine). The owner: "they currently do not shoot the magnum at all when carrying the flag in
# halo 4". A man in view this near: shot on the way home (Bot.carrier_shot), every tier
CARRIER_SHOOT_R = 25.0
ON_WAY_OBJ_LAST = 3.0                    # u from an objective run's point (outside Slayer, Race): its own last steps
# (custom, Nov 23) a runner's stalled way (Bot.reroute): the spot gone round, its reach (u), how long (s), how many at once
REROUTE_R, REROUTE_S, REROUTE_MAX = 2.0, 30.0, 3
# (custom, Nov 13) Demon this near its objective point plays it (Bot.demon_objective): guns, hunts, holds, patrols and,
# off the point, fights stay DEMON_OBJ_MARGIN under the objective (over the 0.15 pick noise and the 0.2 kept-goal bonus);
# a man within DEMON_OBJ_ARM is still fought. Roles whose point is a place to be (not a carrier to chase)
# A teammate already on it (Bot.mate_holds, within DEMON_OBJ_DZ of its floor): the rule lets go, the Demon guards and
# hunts as before (owner, Nov 13)
DEMON_OBJ_NEAR, DEMON_OBJ_MARGIN, DEMON_OBJ_ARM, DEMON_OBJ_DZ = 15.0, 0.4, 3.0, 2.5
DEMON_OBJ_ROLES = ("defender", "runner", "mid")
# (custom, Nov 13) Stockpile: a carrier this near its goal's centre (and its floor) drops the flag there (Bot.stockpile_drop;
# the director counts a flag within 2 u of our goal as in it, banked)
STP_DROP_R, STP_DROP_DZ = 0.8, 1.5
# ... by a player's keys, each tapped STP_DROP_TAP s (held, then let go: a press) in turn every STP_DROP_CYCLE s: the
# weapon switch (Action.cycle, Reach's decoded switch key), then Use (action). A slot choice did not drop it, live
STP_DROP_TAP, STP_DROP_CYCLE = 0.3, 1.6
STP_DROP_TAPS = ((0.0, "cycle"), (0.8, "action"))
# ... standing still first (owner, Nov 13: a tap on the run threw the flag past the zone): no move until its speed is
# under STP_STILL_V u/s, then STP_SETTLE s still before the first tap
STP_STILL_V, STP_SETTLE = 0.3, 0.2
# (custom, Nov 17, owner: "it feels like they just let me kill them for free because they ignore anything but running
# the flag") Reach CTF and Stockpile: a carrier on foot that will die before it gets home drops the flag (the weapon
# switch) and fights the man, then goes back for it (Bot.flag_fight). The flag lies where it would have fallen dead.
# Four Reach CTF traces (Launch Station, Aft Ship, Forge World, Countdown; Nov 13-17): 15 bot carriers killed, 12 with
# 2-4 enemies within 15 u ("one man only" would have caught 3), 0.1-3 s from first damage to death. Hurt within
# FLAG_FIGHT_HURT_S by losses that empty it within FLAG_FIGHT_DIE_S, a man within FLAG_FIGHT_R, home beyond
# FLAG_FIGHT_HOME and the walk home (FLAG_FIGHT_SPEED) longer than that: 7 of the drops it would have made were
# before a death, 4 on carriers that lived (a 3 s horizon: 9 and 12; no horizon: 10 and 21)
FLAG_FIGHT_R = 10.0                # u: the man this near
FLAG_FIGHT_HURT_S = 1.5            # s: the losses counted (Perception.losses)
FLAG_FIGHT_DIE_S = 1.5             # s: at that rate it is empty this soon
FLAG_FIGHT_HOME = 4.0              # u: this near the capture it runs on
FLAG_FIGHT_SPEED = 2.5             # u/s: a carrier's walk home, for the time it would take
FLAG_FIGHT_KNOWN_S = 1.5           # s: a man known this lately (seen, a dot, a hit) is the one to fight
FLAG_FIGHT_TAP = 0.3               # s: the weapon switch held (a press); again at FLAG_FIGHT_RETAP if still carrying
FLAG_FIGHT_RETAP = 0.8
FLAG_FIGHT_DROP_S = 1.5            # s: still carrying after this, the drop failed: it carries on
# (custom, Nov 24) the owner's own drops of the bomb to fight, Condemned Neutral Bomb 20261124-185819 at 418, 422 and
# 428 s: his DMR's first round 0.57, 0.71 and 0.57 s after the drop (the magazine read, the drop read, both each tick).
# The bots' first press waits for it (Bot.drop_ready_wait), then presses and releases until the round shows for at most
# DROP_RETRY_S
DROP_READY_S, DROP_RETRY_S = 0.57, 0.5
# ... and each gun's own (the owner: "I wasnt sure if all weapons had a different ready time"): his rocket launcher's
# first rocket 0.89 s after his drop at 512.5 s (the next a second on, its rate). A gun not measured: the DMR's
DROP_READY_BY = {"rockets": 0.89}


def drop_ready_s(weapon):
    """(custom, Nov 24) How long after a drop of the bomb or flag this gun's first round can go (DROP_READY_BY, else
    DROP_READY_S)."""
    return DROP_READY_BY.get(weapon, DROP_READY_S)
FLAG_FIGHT_HOLD = 8.0              # s: the longest fight before it goes back for the flag
FLAG_FIGHT_LOST = 1.5              # s: the man unknown this long: back for the flag
FLAG_FIGHT_SCORE = 3.3             # the fight on him: over carrying (3.0), regroup (3.0), a committed fight (2.6-2.9)
FLAG_BACK_S, FLAG_BACK_R = 12.0, 20.0   # s after the fight it goes back for the flag while it lies this near (u)
FLAG_BACK_SCORE = 3.1              # over a committed fight on another man: the flag first
FLAG_FIGHT_AGAIN = 6.0             # s after a fight ends before another drop
# (custom, Nov 18, owner: "Add the ctf rule where the runner drops the flag but for neutral bomb assault and one bomb")
# Reach Assault with one bomb in play (Bot.single_bomb: Neutral Bomb's, team 8, or One Bomb's, one goal to plant on): its
# carrier drops it and fights by the same rule, home the goal it plants on. Two-bomb Assault is left as it was.
# (owner: "Make it to where the bomb planter doesnt leave the bomb site if theyre planting or within 4 units of planting
# to avoid a fight. That should be the only priority") Assault in every game, carrying the bomb on foot within
# PLANT_HOLD_R of the goal it plants on: the plant is its only goal (Bot.plant_hold: every other score dropped, a drop to
# fight called off) and its walk onto the goal stands (Bot.plant_stay: no step off it for a grenade, the kit or a mate)
PLANT_HOLD_R = 4.0                 # u (the same as FLAG_FIGHT_HOME: no drop to fight this near, either)
PLANT_HOLD_SCORE = 9.0
PLANT_HOLD_DZ = 1.0                # u: (custom, Nov 23) and within this of the goal's height: its own floor, not under it
# (custom, Nov 18) a Warthog's chaingun spun up on a man just out of sight (Bot.spin_target): the man it was aimed at only,
# for SPIN_KEEP s, within SPIN_R u, the trigger only with the gun on where he went (SPIN_SLACK: the held turret window)
SPIN_KEEP, SPIN_R, SPIN_SLACK = 2.0, 30.0, 4.0
# (custom, Nov 18) the Warthog guns Demon and Mythic aim dead on with (Bot.hog_gun_lock): the chaingun and the Gauss, as
# vehicles.gunner_gun names them
HOG_LOCK_GUNS = ("assault_rifle", "sniper")
DEMON_SIGHT_OVER = ("vehicle", "hold", "objective")   # fought over by a Demon with a man in view (objective: Slayer)
DEMON_LUNGE_DRAW, DEMON_LUNGE_KEEP = 3.0, 4.5   # u: Demon draws a sword or hammer inside the first, puts it away past the second
DEMON_RADAR_TURN_R = 12.0          # u: Demon checks a fresh tracker dot this near (others 3.5), its shield holding
DEMON_STAND_R, DEMON_STAND_COVER = 6.0, 2.5   # u: a man this near, no retreat to cover farther than the second (stand_ground)
DEMON_STAND_FRESH = 0.6            # s: a tracker dot this fresh counts as a man on us
DEMON_STAND_SCORE = 3.2            # the turn on a man on us only on the tracker (as decide's close-dot hunt)
# (custom, Nov 17, owner: "They need to stay in cover and fully recharge their sheilds. currently they do break line of
# sight, but they seem to re challenge when the shields start to recharge, Not at full. Or even 75%") Demon, hurt and out
# of every enemy's sight, holds cover until its shield is full (Bot.demon_recharge). 13 Reach traces, Nov 12-17: of 125
# times a Demon was out of sight under 0.75 shield and unhurt for 0.5 s, 79 waited for a full shield; 46 went back in
# about 0.5 s later at a median 0.56 (a hunt at 3.16-3.42 or a corner push at 2.9-3.07 over the recharge holds' 2.3-3.1).
# Reach had no full-shield rule: the re-peek rule (REPEEK_*) is Halo 4's (demon_odds_rules)
DEMON_FULL = 0.95                  # the shield it waits for (REPEEK_SHIELD's)
DEMON_RECHARGE_ARM = 0.5           # s out of every enemy's sight before the hold starts (a man blinking behind a post is no break)
DEMON_RECHARGE_SCORE = 3.5         # over hunts (3.2-3.42), a trade (3.4), guns (3.15) and pushes; under a losing break (3.6)
DEMON_RECHARGE_HIT = 1.0           # s: shot this lately, it is not hidden: the usual rules (turn on him, other cover)
# (custom, Nov 18, owner: "Only start fights at full shield") hurt, a Demon opens no new fight: into cover from a man in
# view it is not fighting yet (Bot.demon_no_new_fight), then demon_recharge's hold. tools/death_autopsy.py, the 4 Reach
# traces with kill rows (Nov 15-17): 6 of 48 Demon deaths began under full shield (median 0.89), 32 of 48 had 2+ shooters
DEMON_FRESH_COVER_R = 10.0         # u: the farthest cover it walks to off a new man (hidden_spot's reach); none: it fights
# (custom, Nov 18, owner: "a good player knows how to shorten angles, or force an angle that allows them to make a 2v1
# their advantage") a second man with eyes on it: the Demon steps out of his sight, onto a spot the man it fights still
# sees if there is one (Bot.demon_break_second). The owner's 2-on-1 moments (2+ enemies within 40 u with him in view,
# a line of sight on the terrain, Forge World's with its layout's pieces), 4 Reach traces: 22 a 10 minutes alive to
# the Demon's 29.5; he died in 17% of his 47, the Demon in 24% of 157; he was shooting through a median 50% of such a
# moment, the Demon 100% (it stays in the duel with the second man on it)
DEMON_WATCH_R = 40.0               # u: a man farther off is not counted as watching it (tools/death_autopsy.py EXPOSE_R)
DEMON_WATCH_HALF = math.radians(52.5)   # his facing this near the line to it: it is in his view (a 105 degree field)
DEMON_BREAK_RINGS = (1.0, 2.0, 3.0, 4.5, 6.0)   # u: where it looks for a spot out of the second man's sight
DEMON_BREAK_CLOSE = 2.0            # u: a watcher this near: the melee range fight decides, no step away
DEMON_BREAK_HOLD = 1.5             # s a chosen spot is kept while it stays out of his sight
DEMON_BREAK_SCORE = 3.55           # over recharge (3.5), hunts, a trade and pushes; under a losing break (3.6)
# (custom, Nov 18, owner: "only watch the dot on the radar ... if the bot cant see someone else, or is getting shot or in
# a fight", and the map in its radar skills: "if one is behind the wall and the other cant see him what happens then?")
# Demon's radar attention by threat, not by rotation (Bot.radar_threat in look_point; dot_glance off): a man seen, a hit,
# then the dots ranked by the map: one with an open line to it first, then the one soonest round his corner (where he
# comes into view, man_appears' way), its aim held there; one behind walls with a long way round is left. In a fight a
# dot with an open line counts as a second man for demon_break_second. The owner's Forge World 20261118-180057: in all
# 8 of N1ghtR4ven's deaths shot first his radar had the killer within 0.5 u, and dot_glance's 2 s per man turned him at
# 88.2 s from the owner's dot to PacMan's 14 u off, Oreo's sniper 1 s later from 3.8 u
DEMON_RADAR = True
# (custom, Nov 18, owner: "commit to them unless an enemy is close") a run at a power weapon is finished (power_commit)
POWER_COMMIT = True
POWER_COMMIT_CLOSE = 8.0           # u: an enemy known this near can fight it whatever the walls (and beyond: an open line)
POWER_COMMIT_FRESH = 1.5           # s: ... known this lately (seen, radar, a callout, his shots)
POWER_PUSH_ODDS = 1.0              # the men who can fight it: odds this good (they all on it at once) and it pushes on
POWER_RECHARGE_SHIELD = 0.5        # shield under this with an enemy known within POWER_RECHARGE_R: recharge first
POWER_RECHARGE_R = 20.0
POWER_COMMIT_MAX = 25.0            # s: a run this long is no longer held (a way that does not get there)
POWER_COMMIT_MARGIN = 0.5          # over the best other goal (the flip-flop rule adds 0.2 to the goal it has)
DOT_THREAT_R = 20.0                # u: dots this near are ranked (the DOT_RANKED nearest)
DOT_RANKED = 3                     # (2 left the killer out, 12.5 u off past dots at 9.8 and 12.0: 176 s of that match)
DOT_FRESH = 2.5                    # s: a dot (radar or a team callout) at most this old
DOT_SPEED = 2.5                    # u/s: a man's walk round to his corner (Reach's run; his time to come into view)
DOT_IGNORE_S = 4.0                 # s: farther than this from coming into view: left, eyes on its own way
DOT_NEAR_R = 6.0                   # u: a dot this near with no way to him found: the nav's way to him
DOT_SWITCH = 0.4                   # s: the dot watched stays until another is this much sooner
DOT_KEEP = 0.5                     # s: a dot's corner kept while he moves under 1.5 u and it under 1 u (man_appears')
DOT_STALE = 1.0                    # s past that an old corner still stands in while another dot's walk took the tick
DOT_BREAK_FRESH = 1.0              # s: a dot this fresh with an open line on it is a second man in a fight
# (custom, Nov 19, owner: "Danger map, Spawns, Movement facts ... only give it to legendary and up") what a layout taught
# over matches (brain/lore.py, profiles.map_memory). Nobody known: the spots men shot from when people died where it
# walks are checked first (danger_look), each DANGER_LOOK_S, not again for DANGER_RECHECK s, within DANGER_LOOK_R and
# (walking) LOOK_CONE of its way; a radar dot within DOT_SPOT_R of one with a line to it: that spot watched
# (radar_threat). After a kill, SPAWN_WATCH_S s on the spawn spots within SPAWN_WATCH_R in sight (spawn_look). Routes
# round the deadliest lanes when about as short (Terrain.nav avoid). Jumps bots keep falling short of: another way when
# there is one (jump_learned_bad). MAP_MEMORY False: as before
MAP_MEMORY = True
DANGER_LOOK_S, DANGER_RECHECK, DANGER_LOOK_R = 0.8, 8.0, 60.0
DOT_SPOT_R, DOT_SPOT_EDGE = 6.0, 0.5   # u; s: a spot watched over his corner unless the corner is this much sooner
SPAWN_WATCH_S, SPAWN_WATCH_R, SPAWN_LOOK_HOLD = 6.0, 35.0, 1.2
# (owner: "some maps and modes spawns flip if they take it over") this match's enemy respawns of the last minute or so
# lead the history, spots our own side lately came back by are left (Lore.spawn_spots now), and so is a spot a living
# teammate stands within SPAWN_MATE_R of
SPAWN_MATE_R = 10.0
# (custom, Nov 8) Demon leaves a Ghost with this much of its body left or less (may_drive): the owner's 12-20%, the top of
# it for the 0.8 s the Use hold takes (live Blood Crash 20261108-024522: Camper25's Ghost 100% to 6% in 1.5 s, dead in it)
DEMON_GHOST_BAIL = 0.20
# (custom, Nov 8) Halo 4 Demon's fight odds (brain/odds.py; Bot.demon_odds_rules, chase_ok). The owner's answers: the
# team's sightings and radar, no wallhack; Halo 4 Demon only.
# - a man not aware of it is taken on only at ODDS_ENGAGE or better (else it stays out of his sight, cover within
#   ODDS_HIDE_R, the fight dropped): no peek at full men while one shot
# - in a fight under ODDS_BREAK it breaks off to cover it can reach in ODDS_REACH_SHARE of the time it has left
#   (run ODDS_RUN u/s), at ODDS_BREAK_SCORE (over the committed fight 2.9, the close-fight lift, the 3.2 turns); held
#   ODDS_BREAK_HOLD s or until the odds are back over ODDS_BREAK + ODDS_HYST; no hunts while losing
# - a man out of sight is chased only with CHASE_MIN of its vitals left, odds over him alone of CHASE_ODDS or better,
#   and no other enemy known within CHASE_CLEAR_R of where he went
# - threats: men in sight, and men known within ODDS_NEAR_R (the team's sightings, radar, a hit) who start late
#   ODDS_UNSEEN_LATE s more than an unaware man in sight
ODDS_ENGAGE, ODDS_BREAK, ODDS_HYST = 1.25, 0.6, 0.25
# (the model's time left is a worst case: every aware man on a man standing still; running for cover it takes fewer, and
# the calibration scored a person at 0.65 of the pace nearly as well as 0.8: ODDS_REACH_SHARE over 1)
ODDS_REACH_SHARE, ODDS_RUN, ODDS_HIDE_R = 1.25, 2.25, 10.0
ODDS_BREAK_SCORE, ODDS_BREAK_HOLD, ODDS_HIDE_SCORE = 3.6, 1.5, 2.4
CHASE_MIN, CHASE_ODDS, CHASE_CLEAR_R = 0.6, 1.3, 12.0
ODDS_NEAR_R, ODDS_UNSEEN_LATE, ODDS_FRESH = 15.0, 0.6, 1.5
# s under ODDS_BREAK before it breaks. The replay calibration (brain/odds.py ACC), judged by the shield: the line 0.5
# with no hold came 0.75-4 s before 60% of its deaths and in 15% of the fights it went on to win (with a 0.25 s hold:
# 53% and 10%; the pool model's best, 0.7 held 0.25 s: 59% and 16%)
ODDS_PERSIST = 0.0
# (custom, Nov 8) the team's sightings, exact, for Halo 4 Demon (Perception.update): every bot posts the enemies in its
# view each tick {team: {enemy id: (t, pos, vel)}}; a Demon reads those under TEAM_FRESH s old as "team" beliefs
TEAM_SIGHTINGS = {}
TEAM_FRESH = 0.3
# (custom, Nov 18, owner: "add all of that to reach demons and mythics") Halo 4 Demon's fight odds and team play (the
# odds break-off, the trade rule, third party, one-shot callouts, instant trades, regroup cover, chasing only a fight
# it wins, the team's sightings, the press, the retreat juke) for Reach Demon and Mythic too (Bot.team_demon), Reach's
# guns and an enemy's difficulty in the odds (brain/odds.py REACH_GUNS, acc_of). Every bot posts its profile
# (share_sightings): {(map, bot id): profile}, the owner's "always know the attributes of the other bots and the
# difficulty"
BOT_PROFILES = {}
# what the team sees of an enemy's facing: {(map, team): {enemy id: (t, yaw, pos)}}, posted by every bot with him in its
# view (share_sightings; no wallhack: only a man someone on the team sees). Bot.peek_timing reads it
TEAM_FACING = {}
# (custom, Nov 18, owner: "I know ... how long it takes for them to look away") Reach Demon and Mythic: a push or hunt
# onto a man out of its sight who is known (its own view or a teammate's, under PEEK_FRESH s) to face its way within
# PEEK_WATCH_HALF waits where it is, out of his sight, until he looks away, PEEK_WAIT_S at most (Bot.peek_timing). A weak
# man (odds.DANGER_ACC) is not waited for
PEEK_WATCH_HALF = math.radians(35.0)
PEEK_FRESH, PEEK_WAIT_S, PEEK_R, PEEK_WAIT_SCORE = 0.5, 2.0, 25.0, 3.45
# (custom, Nov 22, the owner: "Anything other than standing completely still in the open") Bot.hold_shuffle: a hold on
# the spot (a pre-nade's doorway, a peek waited out) as side steps of SHUFFLE_STEP s at SHUFFLE_MAG of the stick, a
# crouch walk SHUFFLE_CROUCH of them, within SHUFFLE_LEASH u of the spot; a step shows us to the man waited on when
# SHUFFLE_PROBE u to that side has a line from him
SHUFFLE_STEP, SHUFFLE_MAG, SHUFFLE_CROUCH, SHUFFLE_LEASH, SHUFFLE_PROBE = (0.35, 0.8), (0.45, 0.75), 0.25, 0.8, 0.6
# (custom, Nov 22, the owner's "Take Space", from Rainbow Six Siege: "when you clear and area, or kill an enemy you try to
# take space meaning you are taking control of the map") Bot.take_space, Demon and Noble (TAKE_SPACE_TIERS): after the
# man it fought goes down, or a fight ends with nobody known near, the map's next hot spot (power positions, LiDAR's
# Edit spots and the computed ones) toward the objective (Slayer: a power weapon lying out, else where the enemy was
# last known), within SPACE_REACH u and SPACE_FORWARD u nearer it than we are. Held SPACE_QUIET s with nobody seen, or
# until SPACE_KILLS more go down, then the next one; SPACE_STEPS at most, SPACE_ACTIVE s after the last kill. A spot a
# teammate holds (within SPACE_TAKEN_R) or has claimed (TEAM_SPACE) is passed for the next; with none free, it calls in
# and joins him (the owner: "is another anchor here? move to next, or do a call where they can move together"),
# SPACE_PAIR_R u beside him. Scored SPACE_SCORE: over the team's slot, items and patrols, under every fight and hunt.
TEAM_SPACE = {}             # {(map, team): {bot id: (t, spot)}}
TAKE_SPACE_TIERS = ("demon", "noble")       # (profiles.fixed_demon, its Noble label: the owner, "Demon and Noble first")
# (custom, Nov 24, the owner: "Make all Flanker personalities do this, Add it Rusher also" ... "Exclude easy only") a
# Flanker or Rusher of every difficulty but Easy takes space all match (Bot.space_always): from its spawn, no kill
# needed, no SPACE_STEPS or SPACE_ACTIVE end; with no spot forward it looks again after SPACE_RETRY s. Power weapon
# grabs, power vehicle jobs, fights, hunts and recharges still win. Every Take Space picks the owner's own hot spots
# (LiDAR Edit spots: positions.json "owner") first, as if OWN_SPOT_BONUS u nearer
SPACE_ALWAYS = ("flanker",)
SPACE_RETRY, OWN_SPOT_BONUS = 3.0, 6.0
# (custom, Nov 24, the owner: "Build 1,2,3,4,5 all in one phase"; Rushers out of SPACE_ALWAYS: "Rushes should always
# just use sneak paths or flanks and push the entire time", Bot.detour / director.pick_route) the next Take Space spot
# (space_pick), as u off its distance:
#   OWN_SPOT_HIGH   the owner's own hot spot, for Legendary and up (profiles.fixed_high; the others OWN_SPOT_BONUS)
#   SPACE_STALE     x how stale the spot is for the team (Director.coverage_tick: nobody of ours on it lately)
#   HIGH_SPOT       Legendary and up: x its height over its surroundings (positions.json "height") / HIGH_SPOT_U
#   CROSS_BONUS     a Flanker: x how far round the fight (the target) it is from every teammate, CROSS_FULL deg and
#                   more full; a Flanker also takes a spot to the side that sees the target (not only one forward),
#                   no more than CROSS_BACK u farther from the target than it is now, and weighs the target's distance
#                   CROSS_TARGET_K, not 0.3 (round it, not straight at it)
OWN_SPOT_HIGH, SPACE_STALE, HIGH_SPOT, HIGH_SPOT_U = 15.0, 15.0, 4.0, 5.0   # (SPACE_STALE 8 -> 15: "Stronger")
CROSS_BONUS, CROSS_FULL, CROSS_BACK, CROSS_TARGET_K = 20.0, 75.0, 5.0, 0.15
SPACE_REACH, SPACE_FORWARD, SPACE_QUIET, SPACE_KILLS, SPACE_STEPS, SPACE_ACTIVE = 25.0, 2.0, 6.0, 2, 3, 25.0
# (SPACE_SCORE 1.45 first: in the sim the director's Slayer slot, scored "objective" up to 2.0, took 25-40% of its
# ticks and the spot was reached 0-3% of them; 2.2 is over that and under committed fights 2.6+, hunts and cover 3.0+,
# a power weapon grab 3.15+. The window waits while a recharge goes on: cover took 35-45% of them)
SPACE_TAKEN_R, SPACE_PAIR_R, SPACE_SCORE, SPACE_CLEAR_S, SPACE_CLEAR_R = 3.0, 2.5, 2.2, 2.0, 20.0
SPACE_AT_R = 4.5            # u: on its spot (a hold goal loiters 4 u about it in Slayer, 2.5 elsewhere: plan)
# (custom, Nov 27, the owner: "I want good bots to get to power positions more and utilize them like a real high KD
# player would"; "Yes, Noble first") Noble plays the owner's own spots (maps/<map>/owner_profile.json "spots",
# tools/owner_profile.py: where he stood for his kills) in Slayer: its Take Space from its spawn, all match, the next
# spot his best open one within NOBLE_ROT_REACH (his kills a minute there x his K/D there up to 3, halved
# NOBLE_ROT_DIST_K u off), held his own median visit there (clamped to NOBLE_ROT_VISIT s), then the next: visits, not
# a stand. His Anchor 9 (80-29 in 18.5 minutes): 34 visits of a median 3.8 s to his best spot, 23 kills to 4 deaths
NOBLE_ROT_REACH, NOBLE_ROT_DIST_K, NOBLE_ROT_MIN_KILLS, NOBLE_ROT_VISIT, NOBLE_ROT_AT_R = 35.0, 15.0, 3, (2.0, 8.0), 2.0
_OWNER_SPOTS = {}          # map name -> [(spot, value, visit s)] (Bot.noble_rotation)
# (custom, Nov 27, the owner's three, after the sim's first look (Noble 32-46 and 24-48 rotating on a timer, 39-36
# and 33-35 without): "Rotate only when it's safe ... or just after a kill", "Stay longer on a spot that's working:
# a kill there extends the visit", "Pick spots that see where the enemies are") its visit over, on only within
# NOBLE_ROT_KILL_S s of a kill or with no enemy known (NOBLE_ROT_KNOWN_S s) within NOBLE_ROT_SAFE_R u of the way to
# the next spot (Bot.noble_rot_safe); a kill there, a whole visit more; a spot with a line to where an enemy is known
# x NOBLE_ROT_SEE_K (noble_rot_pick)
NOBLE_ROT_SAFE_R, NOBLE_ROT_KNOWN_S, NOBLE_ROT_KILL_S, NOBLE_ROT_SEE_K = 8.0, 4.0, 3.0, 2.0
# (custom, Nov 8) the team's eyes for the fight odds (Bot.share_sightings, mate_kill_times): every bot posts the enemies
# in its view each tick {(map, team): {bot id: (t, enemy ids, accuracy)}}; a Halo 4 Demon's odds count a teammate on
# foot whose post is under TEAM_FRESH s old and has that enemy in it, at his gun's pace over his accuracy (a Demon
# odds.DEMON_ACC, another bot odds.ACC[False]). The owner, Nov 8: "The demon bots can beat me in a 1v1 but in a team
# enviroment they struggle" (live Haven 20261108-182020: 91-94% of the odds rules' break-offs, skipped men and dropped
# hunts came with another Demon within 15 u, the Demons as many as the enemies or more 74-90% of the time)
TEAM_EYES = {}
# (custom, Nov 8) the team's fight targets (Bot.share_sightings): {(map, team): {bot id: (t, the man it fights or None)}}.
# A Halo 4 Demon does not pile onto a man a teammate fights and is beating sooner than it would (Bot.mate_has_him): his
# threat score goes x SPREAD_K and no team-shot lift, and a committed Demon turns to another man in view. Live Haven
# 20261108-182020 and -183706: another Demon was firing on the man in 63% of the Demons' kills (the owner's: 36%), about
# 22 kills a match each to his 50
# (custom, Nov 8) the owner's six for Halo 4 Demon ("Go ahead and try to build these 6 for demon difficulty"),
# Bot.demon_odds_rules / threat / share_sightings / regroup_cover:
# 1 trade rule: in TRADE_MODES a losing fight is broken off only when it would not kill one of them first
#   (odds.kills_first 0); a hunt into a group, and a man not looking it would not beat, the same
TRADE_MODES = ("slayer",)
# (custom, Nov 9) no break-off with a man aiming at it (aware, in sight) within this many u: it fights it out. Today's
# four Halo 4 matches (scratchpad break_range.py): Demon break-offs with the nearest man aiming at it under 6 u died
# within 5 s 74% of the time (35), 6-12 u 69% (13), 12 u+ 0% (6), nobody aiming 36% (87). The owner's report, Warhouse
# 20261109-185804, "Camper delayed heavily to kill me": a Demon with the SAW broke off at 5 u, backed off 3 s firing at
# him twice, then killed him
BREAK_CLOSE_R = 8.0
# x its kill times in the trade rule's count. Replayed (scratchpad odds_replay_trade2.py; Haven 182020, 183706, 203750,
# Blood Crash 141550, Redoubt 010650: 206 Demon deaths, 176 with no kill in its last 4 s; 285 Demon kills), the odds
# line 0.6 with teammates: today's rule warned before 60% of those deaths and in 21% of its won fights; the trade rule
# x1.0 36% and 7%, x1.3 47% and 11%, x1.6 50% and 12%, x2.0 55% and 14%
TRADE_MARGIN = 1.6
# 2 third party: a teammate on foot fighting a man (TEAM_TARGETS) not clearly winning (his time on him over THIRD_EVEN
#   of the man's on him) within THIRD_R of it, the man out of its sight: a hunt to an angle THIRD_ANGLE_R off the
#   teammate's line (THIRD_SCORE), when healthy (CHASE_MIN) and it would kill him first
THIRD_R, THIRD_EVEN, THIRD_ANGLE_R, THIRD_SCORE = 20.0, 0.7, 6.0, 3.0
# 3 one-shot callouts: any bot that sees a man's shield gone posts him (TEAM_CRACKED); a Demon puts a man in sight with
#   his shield gone first (threat x ONE_SHOT_K) and hunts one called out of its sight within CALLOUT_R for CALLOUT_S
#   (CALLOUT_SCORE), when healthy and it would kill him first
TEAM_CRACKED = {}
ONE_SHOT_K, CALLOUT_R, CALLOUT_S, CALLOUT_SCORE = 1.5, 15.0, 2.0, 3.1
# 4 instant trades: every bot posts who is hurting it (TEAM_ATTACKERS); a teammate dead within TRADE_R of it with his
#   attacker posted in his last TRADE_FRESH s: that man is fought or hunted TRADE_S s (TRADE_SCORE), when healthy and
#   it would kill him first (his shield is the fight's, read live). Live Haven: 23% of Demon deaths were traded
TEAM_ATTACKERS = {}
TRADE_R, TRADE_FRESH, TRADE_S, TRADE_SCORE = 20.0, 2.0, 4.0, 3.4
# 5 regroup: a break-off's cover is the reachable one nearest a teammate on foot within REGROUP_MATE_R (regroup_cover)
REGROUP_MATE_R = 25.0
# (custom, Nov 9) Bot.power_grab, Halo 4 Demon: a power gun (rank POWER_GRAB_RANK+, Halo 4's: the SAW 4.0, rockets,
# sniper, laser ...) lying within POWER_GRAB_R is its goal at POWER_GRAB_SCORE (over its hunts 3.2 and the callout
# and third-party pushes, under a trade 3.4 and a break-off 3.6), not with a man in sight within POWER_GRAB_CLOSE
POWER_GRAB_RANK, POWER_GRAB_R, POWER_GRAB_CLOSE, POWER_GRAB_SCORE = 4.0, 15.0, 6.0, 3.3
POWER_UNBAN_R = 3.0      # u flat, its floor (1 u): a power gun banned as out of reach is taken again this close
# (custom, Nov 9) Bot.rearm_point, Halo 4, every tier: every gun but a sidearm empty (main_dry) sends it for a loose gun
# within MAIN_DRY_R, its own kind too (walking over one refills it), at MAIN_DRY_SCORE. Live Haven 20261109-181312:
# 267 of 326 rows of Boltshot fire past 6 u came with the BR or Carbine at 0 rounds, reserve and magazine; rearm went
# only when every gun was empty or the one in hand was low
MAIN_DRY_R, MAIN_DRY_SCORE = 40.0, 3.25
# 6 re-peek with a full shield: REPEEK_S s after a break-off, while its shield is under REPEEK_SHIELD, no hunt and no
#   fight with a man in sight but one hurting it (ODDS_FRESH), one within REPEEK_CLOSE, one with his shield gone, or
#   one a teammate fights; it holds its cover (REPEEK_HOLD_SCORE). The upstream hold (2.3) lost to the 2.9 fight and the
#   3.2 hunts
REPEEK_S, REPEEK_SHIELD, REPEEK_CLOSE, REPEEK_HOLD_SCORE = 10.0, 0.95, 5.0, 3.0
TEAM_TARGETS = {}
SPREAD_K = 0.5
SPREAD_TIE = 0.1     # share: a teammate this much quicker on him has him; within it, the lower bot id keeps him
SPREAD_HOLD = 1.5    # s: a man left to a teammate (demon_commit) scores x SPREAD_K this long after
# (custom, Nov 8) Bot.press_on, Halo 4 Demon (profiles.PRESS 1.0: every fight): with two or more men in view it walks in
# on the one it fights too (upstream holds), while even on the vitals, its shield at his + DEMON_PRESS_LEAD or over, and
# its fight odds, teammates counted, ODDS_ENGAGE or better. Live Haven: 13-23% of its fight decisions had two or more in
# view; its median kill 9.1 u to the owner's 7.6, 1.31 s from first on him to his 1.08
DEMON_PRESS_LEAD = 0.0
# (custom, Nov 8) Bot.nav_jumps: Easy and Normal walk the jumps people take on their way (the nav's jump routes, a jump
# onto a ledge); their hops, fight jumps and jump shots stay by their jump skill (Easy 0: none). The owner: "make easy
# bots jump, they get stuck alot without jumping". Easy's jump skill is 0, and Normal's 0.5 is jittered per bot
# (make_profile): one at 0.497 had no jump routes either. Six Halo 4 matches (scratchpad traverse.py): Easy walking
# between fights went 1.44 u/s, pushed on but under 0.5 u/s 18% of the time, path straightness 0.46, unstuck wiggles 10%
# of it; Normal 1.93 u/s, 4%, 0.73, 2% (on Haven 11%, 0.56, 7%). (Reach: Easy 1.71 u/s, 8%, 0.96)
EASY_NAV_JUMP = True
# (custom, Nov 8) Bot.keeps_gun, Halo 4 Demon: s a weapon swap takes (no shot from either gun meanwhile)
H4_SWAP_S = 0.5
# (custom, Nov 8) Bot.retreat_juke, Halo 4 Demon: the juke across a retreat's walk to cover, its share (the walk keeps
# 0.93 of its speed toward the cover; upstream's mix cut a walk to the side to 0.2)
RETREAT_JUKE = 0.4
# (custom, Nov 8) Bot.reload_check, every tier: out of a fight a magazine at this share of the most it has held or less is
# topped off (was 0.4), not within RELOAD_QUIET s of being hit (a man unseen shooting us)
RELOAD_TOP_OFF, RELOAD_QUIET = 0.8, 1.5
# (custom, Nov 22) reload_check: a man known within RELOAD_THREAT_R u in the last RELOAD_THREAT_S s, or a hit in the last
# RELOAD_HURT_S s: only at RELOAD_LOW of the magazine or less; within RELOAD_KILL_S s of a kill, at RELOAD_AFTER_KILL
RELOAD_THREAT_R, RELOAD_THREAT_S, RELOAD_HURT_S, RELOAD_LOW = 30.0, 3.0, 3.0, 0.25
RELOAD_KILL_S, RELOAD_AFTER_KILL = 4.0, 0.5
# (custom, Nov 8) Demon holding nothing but sidearms with a man in sight past DEMON_STAND_R: off to cover this near at
# DEMON_SIDEARM_SCORE (over the committed fight; Havoc94 out of a dying Ghost with a Boltshot and a Magnum lost 3 on 1)
DEMON_SIDEARMS = frozenset(("magnum", "boltshot", "plasma_pistol", "pistol"))
DEMON_SIDEARM_COVER, DEMON_SIDEARM_SCORE = 12.0, 3.0


def _flat_norm(v, me):
    """v flattened and normalised; none (on the spot): back the way the player faces."""
    f = Vec(v.x, v.y, 0.0)
    return f.norm() if f.flat() > 1e-3 else Vec(-math.cos(me.yaw), -math.sin(me.yaw), 0.0)
TARGET_HOLD = 1.0                      # s a new target in view is kept before another may take over (guide 09 4.5)
# Demon's fight commitment (Bot.demon_commit)
COMMIT_HOLD = 2.0                      # s a target in view is kept before another may take over
COMMIT_MARGIN = 2.0                    # x the threat a man in view must pose to take over (others: 1.25 at full tactics)
COMMIT_GAP, COMMIT_HURT_GAP = 0.8, 1.6   # s out of sight the man fought stays the target (his shield down: longer)
COMMIT_THREAT_R = 10.0                 # u: a man this close aiming at us takes over from one looking away
# (custom, Nov 13, the owner) Demon waits for the man it fights out of sight this long, his shield low / full
# (demon_wait); meanwhile another man takes over only hitting it, at arm's length or an easier kill (demon_easier:
# DEMON_EASIER less shield and body than the Demon), and a radar dot only by the usual nearness rule (turn_ok)
DEMON_WAIT_HURT, DEMON_WAIT_FULL, DEMON_EASIER = 3.0, 1.2, 0.5
# (custom, Nov 13, the owner) the pre-nade (Bot.prenade: Legendary, Blind, Demon): a man it cannot see, known within
# PRENADE_FRESH s, PRENADE_MIN-PRENADE_MAX u off and coming its way, due at his doorway in PRENADE_ETA s; a look for
# one every PRENADE_EVERY s, once per man per PRENADE_PER_MAN s; turn within PRENADE_TURN s to PRENADE_ALIGN rad, the
# button held PRENADE_PRESS s, the angle held PRENADE_HOLD s, the next grenade PRENADE_COOLDOWN s on.
# PRENADE_LOFT: u of aim height over the doorway per u to it, 0 = thrown straight along the view. TODO (the owner: "the grenade
# arc isn't super important right now but note that for later"): a range-to-loft table per game, from a throw test
# (a bot throwing at set pitches, the landings noted) or from native reads of grenades in flight and grenade counts
PRENADE = True
PRENADE_FRESH, PRENADE_MIN, PRENADE_MAX, PRENADE_ETA = 2.0, 4.0, 20.0, (1.0, 2.5)
PRENADE_EVERY, PRENADE_PER_MAN, PRENADE_TURN, PRENADE_ALIGN = 0.25, 10.0, 0.8, 0.12
PRENADE_PRESS, PRENADE_HOLD, PRENADE_COOLDOWN, PRENADE_LOFT = 0.3, 2.5, 6.0, 0.0
# (custom, Nov 18, the owner: Halo Infinite's bots "throw really good grenades ... try to copy what they did") a throw at
# a man in sight solved like Infinite's (brain/nade.py): a landing short of him, the arc that lands there from the
# game's learned grenade speed and gravity, within NADE_CONE of the view, the arc open through the level. The view
# turns onto the solved launch up to NADE_TURN_S, the press when within NADE_ON rad (after the turn cap), the view
# held the grenade's learned delay + NADE_HOLD s; no arc: no throw, another try NADE_RETRY s on. Until the game's
# physics are learned (nade.model None) every throw is as before. NADE_ARC False: as before everywhere
NADE_ARC = True
NADE_TURN_S, NADE_ON, NADE_HOLD, NADE_RETRY = 0.5, 0.05, 0.15, 1.0
NADE_PICK_YAW, NADE_PICK_R = 0.35, (3.0, 30.0)   # the man the throw is at: within this of the plan's aim, this far
HUNT_KEEP = 4.0                        # s fresher another man's trace must be to change whom a hunt goes after (decide)
UPGRADE_GAIN = 0.08                    # loadout_value a loose gun must add to be worth the trip (upgrade_point)
# where a DMR always goes over the assault rifle: in hand at every range while it is loaded (choose_weapon), and never
# dropped for one, the AR given up for one first (drop_slot). Playtest, Nov 7: the bots do not play the AR's close
# fights as people do; the DMR suits them (and a shotgun is not taken over the AR either)
DMR_OVER_AR = {"reach", "h4"}
# (custom, Nov 12) where the Needle Rifle takes the DMR's place: a loose one is worth NEEDLE_SWAP_GAIN to a bot carrying
# a DMR, the DMR given up for it (drop_slot), and it ranks with the DMR (RANK_GAME 3.5, was 3.0). Just over Reach's
# UPGRADE_GAIN_GAME 0.05, under a power gun's gain (the Shotgun's 0.06 up). The owner: "I want bots to pick up the
# needler rifle over a dmr cause its better. but I dont want them to pick it up over a power weapon". A rank of 3.8
# would have done the first and cost the second: from Needle Rifle + AR a sniper, fuel rod or hammer gained 0.02
NEEDLE_OVER_DMR = {"reach"}
NEEDLE_SWAP_GAIN = 0.055
# ... and it gives way to a power gun lying within reach: that one is weighed on its own gain (a Shotgun's 0.06 lost to
# a Needle Rifle a step nearer; ranked over the DMR, its 0.02 of power pull cost the Plasma Launcher its 0.06)
NEEDLE_YIELDS_TO = frozenset(("rockets", "sniper", "focus_rifle", "spartan_laser", "fuelrod", "plasma_launcher",
                              "sword", "gravity_hammer", "shotgun", "grenade_launcher", "concussion_rifle"))
# (custom, Nov 12) guns that take the AR's place (the owner: "I do want every weapon to pretty much outweigh the ar
# combo"): to a bot carrying an AR a loose one is worth just over the game's bar, the AR given up (drop_slot), unless a
# power gun (NEEDLE_YIELDS_TO, or rank 4.0 and up) lies within reach. Their bands' Short and Medium are 1.0 and their
# rank the rifle's (RANK_GAME), so their rank takes no power gun's pull
OVER_AR_GUNS = frozenset(("grenade_launcher", "concussion_rifle"))
OVER_AR_MARGIN = 0.005
# (custom, Nov 12) a power gun (NEEDLE_YIELDS_TO, or rank POWER_PICKUP_RANK and up: Halo 4's sword and hammer 3.8, the
# SAW 4.0) is worth at least the bar + OVER_AR_MARGIN to a bot carrying none, every tier, in these games: in Halo 4 a bot
# on BR + AR took no sword, hammer or SAW (0.07-0.08 over the AR's Short 1.0, at the 0.08 bar); Demons only by power_grab
POWER_PICKUP_GAMES = {"h4", "reach"}
POWER_PICKUP_RANK = 3.8
UPGRADE_R, UPGRADE_ON_WAY = 14.0, 6.0  # u: a better gun this near is weighed; this near, its post does not hold it back
EYES_KEEP = 3.0                        # s every bot keeps watching where a man it saw went (look_point)
HIT_KEEP, HIT_WHIP = 2.0, 0.35         # a hit is turned to this long at least, with this spin at least (Normal's): Easy too
HEARD_KEEP = 1.5                       # a shot heard is looked toward this long at most (look_point)
# a melee press within this (a skilled player's Reach game: 19 close melees at 0.37-1.91 u, median 0.80, 18 within
# 1.18; bots pressing from 1.55 u, raised from 1.3 for the rate, swung at people well out of reach)
MELEE_R = 1.25
# (custom, Nov 10) Halo 4 Demon swings only this near (Bot.melee_r): 8 live Halo 4 matches (Nov 9-10), 246 Demon presses,
# a melee-sized hit (0.4+ of shield and body, or the kill) within 0.6 s: 48% under 0.9 u, 34% at 0.9-1.1, 28% at
# 1.1-1.25, 20% at 1.25-1.5; its walk in on every man (PRESS 1.0) put most of its presses at the old edge
H4_DEMON_MELEE_R = 1.0
# (custom, Nov 10) Halo 4: a loose gun's spot where a bot waited out item_wait's 4 s with nothing taken, counted for
# every bot on both teams; at DEAD_SPOT_FAILS it is skipped by all of them for the match (skip_dead_spots). Halo 4's
# ground_weapons reads the spawn rooms' racked Storm Rifles as loose, and they cannot be taken: live Warhouse
# 20261110-184913, 0 of 26 holds took one, each bot back after every spawn (its own 30 s skip), the Boltshot in hand
# for the swap (gun_to_drop) 3-4 s each time. The owner: "stops in base switches to bolt shot and then leaves".
# A swap that goes through clears the spot's count.
DEAD_SPOT_FAILS = 2
DEAD_SPOTS = {}         # (map name, (round x, round y)) -> waits with nothing taken
DRY_FIGHT_R = 2.5      # u: with every gun empty, a man nearer than this is still fought (a melee), Bot.choose
SWING_R, SWING_COS = 3.0, 0.7   # a melee press needs an enemy this near (a sword lunge 2.25 u) within 45 deg (melee_check)
HEAR_RANGE = 30.0                      # gunfire this close is heard: about where it came from (Perception.update)
ON_THE_WAY = 2.0                       # u: Easy takes only guns this close, it never goes out of its way
COVER_NEAR = 6.0                    # the farthest cover a top bot goes for in a losing fight (less for lower tiers)
SHIELD_BACK = 10.0                  # guide 06: a popped shield is 7-10 s out of the fight; after that untouched, back
ZONE_STEP_IN = 3.0   # u: a zone holder fighting this near its zone (on its floor) fights its way in (keep_in_zone)
STAY_R, STAY_HOLD_R = 2.0, 0.6   # u: this near a loose objective it works by standing on it, a bot stays on it (stay_on),
                                 # its fights kept within STAY_HOLD_R of it (the pickups came 0.07-0.59 u off; at 0.9 a fight drifted 1.3 u off)
STAY_SCORE = 1.4     # staying on it: over all but a fight (a man in sight 1.5 +; it shoots from on it)
# (upstream 0.3.0, build 20261118-1525) Headhunter: a skull the bot has been within SKULL_BY u of for SKULL_TRY s without
# taking, or within STAY_R (where it is held on it, stay_on) for SKULL_PIN s, is left alone SKULL_LEAVE s (Bot.skull_point).
# His simulated 4v4 180 s, skull piles lying on average (Settlement seeds 1 and 2, Boardwalk seed 1): 0.8 u / 4 s 3.1,
# 1.8, 3.3; 2 u / 8 s 3.6, 1.9, 3.9; 2 u / 15 s 3.6, 2.5, 2.9
SKULL_BY, SKULL_TRY, SKULL_PIN, SKULL_LEAVE = 0.8, 4.0, 15.0, 30.0
DEFEND_R, ESCORT_R = 15.0, 12.0     # how far a defender strays from its post, an escort from our flag carrier (keep_role)
DEFEND_HOLD = 6.0                   # a CTF defender closes on a man only this near its post (fight): from cover otherwise
CLOSE_FIGHT_R = 8.0                 # a man in sight this close is fought whatever the role (decide)
GLIMPSE_S = 1.5                     # s: a man out of sight no longer than this is still "in sight" to its post (keep_role)
PRESS_NEAR = 3.0                    # u: a press (press_on) walks in to here; closer, push_in and the melee take over
POWER_NEAR = 15.0                   # u: a power weapon up this near is not held back by a post (keep_role)
REGROUP_MATE = 8.0                  # a teammate this close is support (brain/tracefmt.py FORM_R): no pull-back (regroup_point)
HUNT_R = 12.0                       # an Invasion defender sent at the carrier / a territory being taken strays no farther
# (upstream 0.3.0, build 20261112-2117) games whose objectives are taken on a press of Use (Bot.take taps it), s a beat
TAKE_TAP, TAKE_TAP_S = ("h2",), 0.3
# (upstream 0.3.0, build 20261114-2230) who drives each vehicle: handle -> (bot id, time), stamped every tick by the bot
# at its wheel (Bot.at_wheel): a gunner stays in while someone drives. (custom, Nov 24) Only that rule: his "a gunner out
# for the objective only with 2 or fewer aboard" is not taken (the owner: our CTF runners stay); our rider exits, the
# "there, out" test and parked_ban are unchanged. Held back in a threaded pass (brain/threads.py FLAT)
AT_WHEEL = {}
# (upstream 0.3.0, build 20261112-1632) Halo 3's Elephant (Bot.way_in, elephant_entry; ELEPHANT_GAMES)
ELEPHANT_WELLS = False              # Bot.elephant_entry: the tire wells' climbs onto the deck as ways in (they failed; the open ways)
ENTRY_JUMP_COST = 3.0               # u: an Elephant way in with a jump costs this much more walk than the rear ramp
DECK_RUNUP = 0.9                    # u behind the Elephant deck jump's take-off a bot starts its run at it (Bot.way_in)
STAIR_FOOT_Z = 0.6                  # the Elephant's bay floor at its stairs' foot (over its origin; on them: over this line - 0.15)
TAKEOFF_Z = (-0.3, 0.5)             # the Elephant's jump ways in: the ground at a take-off over its origin (a player's: -0.04 to 0.24)
# (custom, Nov 24) his jump from the bay floor onto the deck is a crouch-jump (its lips at the apex's height or over:
# his Bot.crouch_jump, which ours does not have): off, the deck is reached by its stairs (his own way after three missed
# jumps)
DECK_JUMP = False
# (upstream 0.3.0, build 20261112-1507) Bot.walk_fire: on foot, a gun in hand, on its way somewhere else (the objective,
# a gun, a hunt), it shoots a man in view within WALK_FIRE_CONE of the way it walks and in its gun's reach (or hurting
# it) and walks on, as a person runs at the flag shooting the man in front of him. His live Sandtrap 20261112-135123: on
# those goals bots had a man within 6 u in front with no aim on anyone 62 s, 26 first hits on foot with a gun never
# answered (only watched). (custom, Nov 24, the owner: "Easy to Legendary only; Demon, Noble and Mythic keep only our
# rule") never for profiles.demon_rules (Demon, Noble, Mythic): on_way_target stays theirs. The walk to a vehicle seat
# keeps ours, vehicle_way_target (every tier)
WALK_FIRE, WALK_FIRE_CONE = True, math.radians(60)
# (custom, Nov 10) CTF: the emblem over the man carrying our flag (Halo 4 shows it to everyone): every bot knows where
# he is, as an exact "marker" belief, never a sighting (no shot or recognition through walls), when he is within
# MARKER_R u or its job is him (hunter, cutoff; Perception.update). A cut-off (director.intercepts) keeps within CUT_R
# u of its point and never hunts him off it (that was the walk back after him)
MARKER_R, CUT_R = 30.0, 10.0
# (custom, Nov 10, owner: "the game is about power positions and knowing when to push") Team Slayer, Legendary, Blind,
# Scaling and Demon (profiles.high_ground) on a post (Order "mid": director.slayer_slots' power positions and perches):
# guns, hunts and patrols past ANCHOR_R u of it, or under its floor (ANCHOR_DZ), lose weight by teamwork; farther than
# half that off, or under its floor, getting back outranks them (keep_role). It fights from there and does not walk down
# on a man off it (fight: as a CTF defender). A power weapon up or lying loose is never held back (power_at), nor the
# team's run for one. Live Complex 20261110-193429, 8v8: bots stood on the ground floor 51% of the match, over 4.5 u 0-1%
# (the map's best five positions are there, every one walkable from spawn); posted bots were within 3 u of their post
# 0-9% of their post time, an item, a hunt or a patrol having won (the post scored 0.6-1.2, a gun 1.2, a patrol 1.25)
ANCHOR_R, ANCHOR_DZ = 8.0, 1.5
LOOK_CONE = math.radians(50)        # walking out of a fight, a deliberate look stays this close to the way it goes
H2A_FEET = 0.38                     # H2A reports a body this far above its floor (tools/ground_offset.py: Lockout 0.38,
                                    # Zenith median 0.41); the nav's points lie on the floor
FEET_GAMES = ("h2a_", "h4_")        # ... and Halo 4, the same engine (ground_offset.py, Nov 4: blood_cavern, creeper, blood_crash median
                                    # 0.39-0.40; Halo 3, Reach, Halo 2 0.00-0.02): Bot.feet
GRAVITY = 4.1                       # u/s^2 in Reach (the player's fall onto a Spire heat vent: 1.1 u/s faster
                                    # each 0.27 s)
ESCORT_TRAIL = 3.0                 # an escort's spot: this far behind the carrier, on the side away from home
RUN_DETOUR = 8.0                    # a CTF runner's side trip (a fight, an item) past this many units off its line: strays
PRESS_COVER_R = 12.0                # u: an Invasion attacker covering the territory strays past this off its spot (keep_role)
STAGE_D, STAGE_WAIT = 18.0, 6.0     # a CTF runner this near their flag with no teammate within 8 u waits this long for one
STAGE_CLEAR_WAIT = 8.0              # ... and this long, with company, for their base to clear (guide 07: keep_role)
STAGE_OUT = 6.0                     # a wait under way ends only this far past STAGE_D (a cover spot on the edge reset it)
STAGE_MATE = 12.0                   # company: a teammate this close (the lead escort clears 9 u ahead of the runner)
# A CTF runner with company goes in, guarded or not; inside GRAB_R of their flag on its stand the grab outranks a new
# fight and a retreat (GRAB_SCORE; a committed fight still wins). Both Halo 3 CTF games went 0-0 live; the sim on The
# Pit, 8v8 Legendary, 3 x 300 s: 2 pulls, 1 capture. Its runners spent 39% of their time 12-18 u out holding for a
# clear base (8v8: never clear), 16-29% backing off to cover, and no life of 41 came within 6 u of the stand
# (logs/tmp/runner_probe.py). GRAB_R 0 and STAGE_NEED_CLEAR True: the old play (A/B)
GRAB_R, GRAB_SCORE = 8.0, 2.4
# (custom, Nov 12) Headhunter: a banker's drop point scores this + per skull carried (up to the cap): 1 skull 3.3, 3+
# skulls 3.5-4.0, over a hunt (3.16) always and over a seen enemy's fight (3.41) from 3 skulls
HH_BANK_SCORE, HH_BANK_PER, HH_BANK_CAP = 3.2, 0.1, 8
GRAB_NEEDS_COMPANY, GRAB_MATE_R = True, 10.0   # (wave 2: guarded, the grab only with a teammate this near: grab_ok)
STAGE_NEED_CLEAR = False
KING_TAKE_IN = True                 # a King hill held by theirs is gone into with company, not waited out (keep_role)
SCREEN_R = 10.0                     # u: a carry's screen strays no farther from its spot (keep_role)
ONE_FLAG_PRESS = True               # One Flag attackers press as Invasion attackers do (Bot.pressing; False: A/B)
STALE_S = 6.0                       # a fight with nobody hurt this long (past 6 u): the shots do not land (break_stalemates)
# where a precision weapon aims is a decision, not the hands (those stay the same every tier): Easy aims at
# the chest 65% of the time, shield or not; the rest time the head shot (guide 03: center of mass until his
# shield pops, then the head), as often as guide 01 says: a Regular about half the time, Veteran consistent,
# Elite near-perfect. In the player's Settlement game chest shots landed 50%, head shots 31% Easy 20% (the
# player: Easy bots kept up with Legendary in H2A SWAT, where one head shot kills)
HEAD_AIM = {"novice": 0.20, "average": 0.5, "strong": 0.9, "top": 0.97, "demon": 0.97}

# how much a player wants each weapon in hand (CE: the pistol is the all-round king)
WEAPON_RANK = {"rockets": 5.0, "sniper": 4.0, "fuelrod": 4.0, "shotgun": 3.0, "pistol": 3.2,
               "plasma_rifle": 2.2, "assault_rifle": 2.0, "needler": 2.0, "flamethrower": 2.0, "plasma_pistol": 1.5,
               # Halo 2: the battle rifle is the all-round king, the magnum and SMG are spawn weapons
               "sword": 4.5, "beam_rifle": 4.0, "battle_rifle": 3.6, "covenant_carbine": 3.0, "brute_shot": 2.6,
               "brute_plasma_rifle": 1.9, "magnum": 1.8, "smg": 1.6, "sentinel_beam": 1.4,
               # Halo 3 (the AR is a fair starting weapon there; excavator = the Mauler)
               "spartan_laser": 4.6, "gravity_hammer": 4.0, "excavator": 2.6, "missile_pod": 2.2,
               "spike_rifle": 1.6,
               # Halo: Reach (the DMR is the all-round king)
               "dmr": 3.6, "needle_rifle": 3.0, "focus_rifle": 3.2, "grenade_launcher": 3.0,
               "plasma_launcher": 3.8, "concussion_rifle": 2.8,
               # Halo 4: the DMR / BR / light rifle trade the all-round crown; the binary rifle and
               # incineration cannon are the power weapons
               "lightrifle": 3.5, "binary_rifle": 4.4, "railgun": 4.0, "incineration_cannon": 4.6,
               "scattershot": 3.0, "lmg": 2.4, "sticky_detonator": 2.8, "boltshot": 1.8,
               # (custom: Halo 4's storm_assault_carbine / storm_forerunner_smg read as these names, live.py TAG_ALIAS,
               # one lookup: unranked they fell to 1.0, below every gun; the Plasma Rifle's and a little over the SMG's)
               "storm_rifle": 2.2, "suppressor": 1.8}
FIRE_GAP = {"pistol": 0.19, "assault_rifle": 0.07, "sniper": 0.9, "rockets": 1.1, "fuelrod": 0.6,  # human cadence floor
            "plasma_pistol": 0.15, "plasma_rifle": 0.1, "needler": 0.12, "shotgun": 0.75, "flamethrower": 0.05,
            # Halo 2 (fire is a press: each pulse is one shot or one burst)
            "battle_rifle": 0.45, "smg": 0.07, "magnum": 0.2, "sword": 0.6, "brute_shot": 0.9,
            "covenant_carbine": 0.25, "beam_rifle": 0.5, "brute_plasma_rifle": 0.09, "sentinel_beam": 0.05,
            # Halo 3 (ponytail: the laser charges while held, pulses do not charge it)
            "spartan_laser": 3.0, "missile_pod": 0.8, "excavator": 0.5, "gravity_hammer": 1.0, "spike_rifle": 0.08,
            # Halo: Reach
            "dmr": 0.4, "needle_rifle": 0.3, "focus_rifle": 0.05, "grenade_launcher": 1.0,
            "plasma_launcher": 2.0, "concussion_rifle": 0.6,
            # Halo 4
            "lightrifle": 0.45, "binary_rifle": 1.5, "railgun": 1.6, "incineration_cannon": 1.8,
            "scattershot": 0.7, "lmg": 0.07, "sticky_detonator": 1.0, "boltshot": 0.3}
# automatic weapons (a held trigger streams rounds; the rest fire once a press). Guide 01 Short band
# (under 4 units): bloom hardly matters there, so an automatic sprays (guide 01: the AR's "spray plus
# melee at Short band"); taps are for Medium and Long. Rifles keep their pacing: Halo 3's BR needs
# about 0.5 s between bursts (guide 01: 4 bursts in 1.5 s), more than FIRE_GAP's 0.45
AUTO = {"assault_rifle", "smg", "smg_silenced", "plasma_rifle", "plasma_rifle_red", "brute_plasma_rifle",
        "sentinel_beam", "spike_rifle", "needler", "flamethrower", "lmg", "focus_rifle", "plasma_repeater",
        "storm_rifle", "suppressor"}
BEAM = {"focus_rifle", "sentinel_beam"}   # a continuous beam: held on the man at any range, never in bursts
NADE_CLEAR, NADE_FUSE = 4.5, 3.0          # u, s: the spot its own grenade went is kept clear of this long
# (custom, Nov 18) a live grenade by us (snap.grenades, LiveReach.grenades): run out of its blast (Bot.enemy_grenade).
# Halo Infinite's bots do the same as a fixed reflex (its Avoid behaviour: 0.9 over everything but a vehicle, ODST and
# Spartan only); here every tier but Easy, after its reaction and a notice time that shrinks with awareness
NADE_DODGE_R = 4.0       # u, flat: a grenade (or where its flight puts it in NADE_DODGE_LOOK s) this close is run from
NADE_DODGE_DZ = 2.5      # u: and this near our height (one on a floor above or below is not ours)
NADE_DODGE_LOOK = 0.4    # s: a grenade still moving: where it will be this soon (its rolls and short arcs)
NADE_OWN_R = 1.5         # u: one first seen this close to us within NADE_OWN_S of its first sight is our own throw
NADE_OWN_S = 0.3
NADE_NOTICE = 0.3        # s, times (1 - aware): the time to notice it, over the tier's reaction (Demon / Legendary 0)
NADE_REACT_MIN = 0.2     # s: no one moves for one sooner than this after it shows
SHORT_BAND = 4.0
CLOSE = 2.5      # inside this a fight is close quarters: the automatic or shotgun comes out, rifles spam
# the fastest a skilled player fires each semi-automatic (s between presses) when misses cost little:
# Short band spam (guide 03: "At Short band spam"). FIRE_GAP stays the paced Medium cadence, a little
# slower at Long
FIRE_FAST = {"pistol": 0.14, "magnum": 0.15, "dmr": 0.2, "needle_rifle": 0.16, "covenant_carbine": 0.16,
             "battle_rifle": 0.38, "lightrifle": 0.38, "plasma_pistol": 0.12, "boltshot": 0.15,
             "sniper": 0.6, "beam_rifle": 0.4, "binary_rifle": 1.2,
             # up close the shotgun is pressed as the player does, the game firing as soon as it can: his presses 0.24
             # s apart (median of 30, five Reach collector files, logs/tmp/owner_shotgun.py); at 0.75 s the bot fired
             # under its rate
             "shotgun": 0.2, "scattershot": 0.2}
# a splash weapon's own blast reaches the shooter inside this (guide 03: a rocket kills within ~8 ft and
# strips shields to ~15 ft): closer than this the bot switches, melees, or fires only as a last trade
BLAST = {"rockets": 2.0, "fuelrod": 1.8, "plasma_launcher": 1.6, "incineration_cannon": 2.2,
         "grenade_launcher": 1.5, "brute_shot": 1.2, "concussion_rifle": 1.2, "missile_pod": 1.5,
         "sticky_detonator": 1.5}
# weapons fired by a held charge (guide 03): "release" fires when let go (plasma pistol overcharge, the
# plasma launcher's bombs, railgun, boltshot), "auto" fires by itself once charged while still held
# (spartan laser); seconds of hold the bot wants
CHARGE = {"plasma_pistol": ("release", 0.9), "plasma_launcher": ("release", 1.6), "railgun": ("release", 1.1),
          "boltshot": ("release", 1.0), "spartan_laser": ("auto", 3.0)}
# the plasma launcher on a vehicle: its bombs lock one by one while the reticle holds it, then the red reticle; the player
# (Breakpoint 20261102-184132, a Banshee at 14-25 u, logs/tmp/pl_spells.py) held his reticle within 4 deg of it 2.4, 2.2
# and 4.4 s before letting go, the last volley killed it. Charged and the reticle on it this long, then let go
PL_LOCK_S, PL_LOCK_R, PL_SLIP = 2.2, 1.5, 0.3   # s, u (the reticle on a vehicle: within this of its middle), s
# melee-only weapons attack with the trigger the moment the reticle turns red: the man within the weapon's autoaim range
# and its autoaim angle of the crosshair (the game's own lunge test). OBSERVED in the kits' weapon tags (tool.exe
# export-tag-to-xml): Reach, Halo 4, H2A swords (and Halo 4's Flood prongs, H2A's infected sword) autoaim range 2.25 u,
# angle 6 deg; the gravity hammer (Reach, Halo 4) 1.35 u, 10 deg
LUNGE = {"sword": 2.25, "gravity_hammer": 1.35}
LUNGE_AWAY = 5.0     # (custom, Nov 22) off a sword or hammer's score with nobody near and a loaded gun beside it (choose_weapon)
ON_SIGHT_R = 0.22    # (custom, Nov 22) u: the view this near a part of a man in sight is on him (Bot.on_sight_fire)
# (custom, Nov 22) Noble's DMR within NOBLE_FAST_R u (Bot.fire_gap): the owner's measured fastest pace while his shield
# holds, his paced last shot once it is down
NOBLE_FAST_R, NOBLE_DMR_FAST, NOBLE_KILL_PACE = 7.0, 0.367, 0.55
NOBLE_FLICKER_S = 1.0   # (custom, Nov 22) s: Noble's fight held on a man seen, or who hit it, this recently (noble_flicker)
# (custom, Nov 23, the owner: "add the ability for the bots to miss on their opening shot but keep it realistic"; Noble,
# the DMR and Needle Rifle, the first shot, "Is 1 in 4 a good start?") Noble's opening shot at a man it was not just
# shooting (none at him for NOBLE_OPENER_GAP s) misses NOBLE_OPENER_MISS of the time on average, more on a big swing onto
# him or a man strafing, less on one dead ahead and still (Bot.noble_opener_miss). The miss goes just past his edge on
# the side the swing was going, a flick that went wide: the point Noble aims and the shot correction snaps to (its
# noble_point; the correction itself unchanged). A planned miss is kept out of the shot book (noble_fired)
NOBLE_MISS_GUNS = ("dmr", "needle_rifle")
NOBLE_OPENER_MISS = 0.25
NOBLE_OPENER_GAP = 3.0      # s with no shot at him before a shot is an opener again
NOBLE_OPENER_HOLD = 2.0     # s an opener's miss waits for its shot; past it, no miss (it never fired)
NOBLE_MISS_BODY_LAT, NOBLE_MISS_HEAD_LAT = 0.32, 0.17   # u off his middle: past an arm (0.16) / the side of the head (0.08)
ON_SIGHT_HIT_S = 1.0  # (custom, Nov 22) s: a man who hit it this recently has a line to it, the map's checks or not
# u: a sword or hammer this near is met with the shotgun. The Flood close 3 u/s, 6 with a thruster: a swap begun here has
# it out before they are in its reach (2.5 u). Past it the guns go by range (the magnum hits him on his way in): at 10 u
# survivors held the shotgun from 10 u in, walked at the Flood and fired nothing (Wraparound playtest, Nov 6 16:01)
RUSH_R = 6.0
LUNGE_ANGLE = {"sword": math.radians(6.0), "gravity_hammer": math.radians(10.0)}
LUNGE_BODY = 0.15     # u: half a Spartan's width, the part of him the red cone may touch (INFERRED: tags give width 0)
# ... per game where the kit has no tags here: a skilled player's Halo 3 sword kills came from first presses at 1.2-2.0 u
# (Construct, The Pit: logs/tmp/swordlunge.py over his collect files; H3EK's tags are packed); Halo 2's lunge is the
# long one (guide 03: ~22 ft)
LUNGE_GAME = {"h3": {"sword": 1.8}, "h2": {"sword": 2.2}}
# games whose sword / hammer attack is the melee action (Reach's tags: "melee only"; Halo 4 Flood live: 138 trigger
# presses no damage, with the melee bit 44 presses 9 kills; H2A INFERRED: Halo 4's engine)
MELEE_TRIGGER = {"reach", "h4", "h2a"}
SWORD_OPEN = 8.0     # u: past this a sword or hammer holder does not cross the open at a man aiming at it (sword_cover)
CLASH_MELEE = (0.15, 0.7)   # s after its own sword press: a sword man still standing in reach is a clash (parried), and
                            # the winner's quick melee follows (issue #3); Easy never does it
# the gap between sword presses while he is in reach: the player pressed every 0.15-0.22 s as he closed until one landed
# (a press past the red reticle whiffs, the next one lunges); one press then 0.6 s of nothing missed live (The Pit
# 199.95 s: the one press at 1.5 u, no damage, dead at 200.19)
LUNGE_GAP = 0.17
SHOTGUN_SLACK = 0.7   # a shotgun fires this far past its band: the two-shot range (guide 03: ~20 ft)
OUT_OF_REACH = 2.2    # past reach() times this a gun holds fire but for a deterrent burst (fight): Medium-band bursts
                      # stay (an SMG at 8 u, an AR at 10, guide 03), across the map does not
STRAFE_JUMP = 0.187   # chance of a jump at each strafe change in a fight (times jump skill and 0.5 + jumpiness; 0.22 before)
STRAFE_PAUSE = 0.25   # chance of a 0.2-0.4 s stop at a juke's turn (0.40 and 0.25-0.5 s from: live Spire
                      # fight strafe 0.90 u/s to the player's 0.70, then Forge World 0.55 to his
                      # 0.89)
HOP_RATE = 0.306      # hops a second while running out of a fight (times jump skill and 0.5 + jumpiness; 0.15 before: Legendary 1.9 jumps a minute to the player's 3.8, 0.24 to, 0.36 to)
PLANT = 0.4           # share of fights a bot plants its feet for the long shots (past 10 u, precision guns 14; 0.5, 8 and 12 before; 0.3 to: strafe 0.88-1.02 u/s to the player's 0.70)
AIR_HIGH, AIR_LOW = 9.0, 2.5   # aircraft over the ground: travelling in painted high air, attack runs in painted low air
AIR_LOOK_MAX = 60.0   # u: the farthest a pilot's probe looks ahead (Bot.air_guard; tools/vehicle_clearance.py's FAR)
AIR_SIDES = (math.pi / 2, -math.pi / 2, math.pi / 4, -math.pi / 4, 3 * math.pi / 4, -3 * math.pi / 4)   # its side probes
# Bot.travel_boost: from this far from where it goes (u), the nose within the cone of its way, open for the seconds at
# twice its speed (the player's ground ttc 10th percentile 0.6-0.9 s at his speed, tools/vehicle_clearance.py)
TRAVEL_BOOST_FROM, TRAVEL_BOOST_CONE, TRAVEL_BOOST_S = 15.0, math.radians(20.0), 1.0
CHAINGUN_HEAT = (13.5, 3.3)   # s: Reach's Warthog chaingun, fire to overheat and all cooled again (Bot.chaingun_heat)
# A Banshee's attack runs, a skilled player's (Spire match 232250: 169 s, 17 runs, 20 turn-arounds;
# logs/tmp/owner_banshee.py): a run starts 15-30 u out (median 20) and closes to 1-15 u, nose on him; the plasma cannons
# in taps from 10-28 u (median 15.6); the right button (Reach's boost, not a weapon) held about 2.4 s from 7-36 u
# (median 21.5), about every 6 s; past him it flies on straight and climbs to 20-28 u off, then turns back hard (13 to 4
# u/s). The bomb is cycled to (FUELROD_*, Bot.fuel_rod)
PASS_START, PASS_OVER, PASS_EXTEND, PASS_OUT_S, PASS_START_H, PASS_START_MIN = 15.0, 6.0, 22.0, 6.0, 15.0, 12.0
CANNON_R = 28.0
# (custom, Nov 15) Reach's boost reaches the game now (maps/_inputs/reach.json "fire2", the owner's Boneyard capture:
# Ghost 5.0 -> 8.2 u/s, Banshee 4.9 -> 10.2). A Reach pilot's run boosts on the way in only past CANNON_R with its nose
# within TRAVEL_BOOST_CONE of him (the old on-target hold from 12-36 u ran the dive at 10 u/s past AIR_RUN_SPEED), and on
# the way out (the player's way out ran 13 u/s). Turning back with him more than AIR_TIGHT_TURN off the nose it pulls
# the throttle back (AIR_TIGHT_THROTTLE): his Banshee turned 105 deg/s so (median, 408 ticks), 66 at full throttle, 32
# boosted
AIR_TIGHT_TURN, AIR_TIGHT_THROTTLE = math.radians(60.0), -1.0
# (custom, Nov 15) Reach kinds whose travel boost is held the whole open leg, not in the keyboard player's taps
# (vehicles.TRAVEL_BOOST): the owner's Ghost held it 10.7 s at 8 u/s with no fall-off, his Banshee 4 s at 10-12 u/s
TRAVEL_BOOST_HELD = {"ghost", "banshee"}
# (custom, Nov 15) the Reach Ghost's bolts fly 29.3 u/s (152 bolts, the owner's Boneyard capture, logs/reach_shot_
# capture_20261115-184247; p10-p90 29.2-29.5), not the plasma rifle's 37 its lead was figured with
REACH_GHOST_BOLT = 29.3
AIR_GUN_R = 1.5       # u: an aircraft's guns fire with its nose this near his middle (Bot.air_pass)
# (custom, Nov 24, the owner: Banshees "dont get mutilated at once, but also theyre not flying freely") a bot on foot holds
# fire on the crew of an enemy aircraft of these kinds until it has killed profiles.air_hold_kills of the bot's team
# (Bot.air_hold; the kills: tools/air_kills.py, live only, snap.air_kills), or one of its crew hit the bot in the last
# AIR_SELF_DEFENCE_S s ("Yes, in self-defence")
AIR_HOLD_KINDS = {"banshee", "falcon"}
AIR_SELF_DEFENCE_S = 3.0
# (custom) Bot.air_pass under a low roof: a run's start height at most the room under it (air_ceiling) less AIR_ROOM_SPARE,
# never under AIR_ROOM_MIN over the floor
AIR_ROOM_SPARE, AIR_ROOM_MIN = 1.0, 4.0
# (custom, Nov 8) Bot.air_pass's dive in gun range: held near AIR_RUN_SPEED u/s (throttle down to AIR_RUN_THROTTLE_MIN
# when faster), and ended by height only under AIR_RUN_LOW u over the floor within 12 u of him (the owner's Halo 4 runs)
AIR_RUN_SPEED, AIR_RUN_THROTTLE_MIN, AIR_RUN_LOW = 6.0, 0.15, 2.5
AIR_RUN_FROM = 8.0    # u flat: a man ahead this far off or more is dived on at once (air_pass; his runs fired from 10-19 u)
AIR_JINK, AIR_JINK_S = 0.4, 1.0   # rad, s: shot at in a run's way in (out of gun range) or way out, a swerve that long
# (custom, Nov 13) a pilot's attack goes on out of sight (Bot.air_keep): the run's man, in its beliefs from the last
# AIR_KEEP_S and within AIR_KEEP_R, stays its target through the way out and the turn back. A run lasted 0.1-0.3 s
# (median, five matches): flown past him, or swung off him by a wall guard, he was out of view, the attack was
# dropped for the trip to its objective, and the way out and the turn back into the next run never happened
AIR_KEEP_S, AIR_KEEP_R = 6.0, 60.0
TANK_BACK_S = 2.5     # (custom, Nov 13) s: a wedged tank backs off this long, its view on its way on (Bot.drive)
# (custom, Nov 24, the owner: "Yes, match Bungie") Reach's campaign Wraith driver (Bot.reach_wraith_fight), from HREK's
# tags: ai\generic.character "vehicle properties" wraith (stationary fight (tanks); charge consider 8 u, abort 10 u,
# look-ahead 1.25 s, repeat timeout 10 s, tight angle 0.25 within 3 u; turtling recent damage 0.2, min time 5 s, timeout
# 10 s) and its wraith_mortar weapon (normal combat range 8-16 u, minimum firing range 4 u). The window its damage is
# "recent" over is not in the tags: WRAITH_HURT_S is ours
WRAITH_RANGE = (8.0, 16.0)
WRAITH_CHARGE_D, WRAITH_CHARGE_ABORT, WRAITH_CHARGE_LEAD, WRAITH_CHARGE_EVERY = 8.0, 10.0, 1.25, 10.0
WRAITH_TIGHT_D, WRAITH_TIGHT_ANGLE = 3.0, 0.25
WRAITH_CHARGE_MAX_S = 6.0       # (ours: a charge's longest, as Bot.drive's run at a man)
WRAITH_TURTLE_HURT, WRAITH_HURT_S, WRAITH_TURTLE_MIN, WRAITH_TURTLE_MAX = 0.2, 3.0, 5.0, 10.0
WRAITH_MIN_FIRE = 4.0
# (custom, Nov 24, the owner's picks from the campaign comparison; Reach, every tier but Easy: Easy never fights at the
# wheel) The Revenant's gun (generic.character weapons properties revenant_plasma_turret: normal combat range 7-15 u,
# minimum firing range 4 u, maximum 25 u): it holds REVENANT_RANGE, no shot inside REVENANT_MIN_FIRE (its own splash) nor
# past REVENANT_MAX_FIRE
REVENANT_RANGE, REVENANT_MIN_FIRE, REVENANT_MAX_FIRE = (7.0, 15.0), 4.0, 25.0
# The Scorpion's turns (generic.character vehicle properties scorpion: turn / goal / direction min throttle scale 0.6,
# oversteering scale 2): its throttle never under SCORPION_TURN_THROTTLE on its way; its view leads a turn by as much
# again as it is off (SCORPION_OVERSTEER), the extra at most SCORPION_OVERSTEER_MAX rad
SCORPION_TURN_THROTTLE, SCORPION_OVERSTEER, SCORPION_OVERSTEER_MAX = 0.6, 2.0, 0.5


def tank_ground(v, T=None):
    """(custom, Nov 13) The ground keywords for Terrain.vnav / drive_clear: a tank's own (use_vground) for a
    Scorpion, Wraith or Mantis on a terrain with sizes (T.use_vground), none for the rest (stand-ins take none)."""
    return {"big": True} if (v is not None and vehicles.kind_of(v["kind"]) in vehicles.TANKS
                           and hasattr(T, "use_vground")) else {}
# an attack run's ground check (Bot.air_guard): its path along the nose AIR_PULL_S ahead at its speed, under AIR_RUN_FLOOR
# over the floor there: pull out and end the run. (The old rule, 6.8 u over the highest floor within 6 u of four points
# 2.5 s on, fired on 44% of a replayed Shrine Banshee's ticks and held every dive 16 u over him: tools/air_replay.py)
AIR_PULL_S, AIR_RUN_FLOOR = 1.2, 1.5
BOMB_ROOM_R = 4.0     # u: an enemy known this near an objective room is in it (Bot.bomb_room; Spire's two are 7.6 u apart)
AIR_CEIL = 3.0       # u: off a run, floors this far over an aircraft still count as ones to climb over (Bot.air_guard)
AIR_VTOL_CLIMB = 3.0  # u/s: a Falcon's / Hornet's climb on its vertical input (trace 20261105-201917: 3.0-3.2 u/s up)
AIR_ARRIVE_R = 10.0  # u: an aircraft this near where it goes (flat, on its level) is there (drive: it sets down, gets out)
AIR_ROOF_M = 2.5     # u: an aircraft's middle stays this far under the map's roof (Terrain.air_roof; Bot.air_roof_guard)
# (custom, Nov 18) Reach, under a soft roof (Terrain.air_roof_soft: a soft_safe top, a soft kill's bottom; a countdown
# over it, no instant death): the margin is AIR_ROOF_SOFT_M and the no-climb band under it AIR_ROOF_SOFT_BAND (else
# AIR_ROOF_M and AIR_ROOF_BAND). Boneyard's soft_safe top is 4.0 z, its tall structures' tops about 0 z: 2.5 u off and no
# climb in the 1.5 u under that held a Banshee under 0 z, 0.5-1 u over the roofs, and the run's ground look ended 13 of
# PwnageTV's 15 runs 22-29 u off (trace_reach_70_boneyard_20261118-185212: two bomb tries in 84 s; the owner's bomb
# dives start ~10 u over him). Replayed (tools/air_replay.py, the map's volumes on, 4 seeds, 4.5 u/s): ticks into the
# level 39 -> 13. (A level flight over a roof under the run, the run kept, was tried and left out: 22 bomb starts to 28,
# 193 ticks into the level)
AIR_ROOF_SOFT_M, AIR_ROOF_SOFT_BAND, AIR_ROOF_BAND = 1.5, 0.5, 1.5
# (in Reach that right button is the Banshee's boost, not a weapon: his speed held 8.8 u/s, not held 4.3, every hold of
# 1 s or more faster; logs/tmp/owner_rmb_speed.py.) Reach's fuel rod is cycled to like a secondary: 10 shots from 10-31
# u (median 16.5), about every 17 s; the cycle to the shot 0.67 s, the shot to the cycle back 0.44 s
# (logs/tmp/owner_fuelrod.py, his key 1 pairs)
FUELROD_R, FUELROD_EVERY, FUELROD_FIRE, FUELROD_SHOT, FUELROD_BACK = (10.0, 31.0), 6.0, 0.67, 0.15, 0.44
# (custom, Nov 13: the owner, "I'd like the reach and halo 4 banshee pilots to use the bomb a lot more as it's a lot
# stronger than the plasma casters") FUELROD_EVERY 15 -> 6 s, about a bomb a run (his Reach rhythm was one every
# 17 s; the game's own recharge is not read: a cycle to a bomb still recharging costs 1.3 s of cannons); the bomb
# goes with the nose within BOMB_GUN_R of him (its blast), not the cannons' AIR_GUN_R. Recent matches: 3-8 bombs
BOMB_GUN_R = 3.0
# (custom, Nov 15) Reach's bomb first, the owner's Boneyard capture on a controller (logs/boost_capture_reach_20261115-
# 191207, logs/reach_shot_capture_20261115-191208: "the bomb first method which is usually better"): spammed, one bomb
# every 3.06-3.08 s (7 bombs), so REACH_FUELROD's every is that recharge; the cycle to the shot 0.20-0.25 s, the shot to
# the cycle back 0.12 s, the cannons 0.15 s after that (the keyboard's 0.67 / 0.44 above were his key 1 pairs). His
# bombs flew 19-22 u/s (REACH_BOMB_SPEED, the lead while it is selected) and landed within 0.7 u of his aim line from
# 10-20 u. (every, cycle to shot, trigger tap, shot to cycle back), s
REACH_FUELROD = (3.2, 0.25, 0.12, 0.05)       # (every: 0.1 s over the recharge, a press on a bomb not ready is wasted)
REACH_BOMB_SPEED = 20.0
# (custom, Nov 17) Reach's bomb as the owner's bomb kills had it (tools/owner_bomb_kills.py, his 21 Boneyard bomb kills,
# logs/owner_bomb_kills_reach_70_boneyard_20261117-185650.json; "Only record the ones where i got kills with the bomb"):
# let go 3.8-17.3 u off (median 11.5; 6 under 10 u, none past 20), REACH_BOMB_R; 6.5 u over him (median) with the nose
# 0.71 rad down, so a run with the bomb ready comes in over him (REACH_BOMB_OVER) and dives onto him. Halo 4 keeps
# FUELROD_R
REACH_BOMB_R = (6.0, 18.0)
REACH_BOMB_OVER = 6.5
# (custom, Nov 17) a pilot's run stays on its man out of sight this long while another is in sight (Bot.run_hold): C2IR
# (Boneyard 20261117-185650) switched its run's man 10 times among six in a 22 s ride, finishing no run
AIR_RUN_HOLD_S = 2.5
# (custom, Nov 19) ... unless a man in sight is within AIR_RUN_SWITCH_R: on him (Bot.run_hold). In tools/banshee_sim.py's
# Boneyard drills a pilot had no man of its run in sight on half its ticks; when it had none at all, another stood in the
# open within 30 u a quarter of the time, and one within the bomb's 18 u on 17% of every tick
AIR_RUN_SWITCH_R = 22.0
# (custom, Nov 20) a Reach bomber's: tools/banshee_sim.py, Boneyard (10 games): 1203 runs, median 0.7 s; 799 ended on a
# switch to another man while the old one lived, the new one farther in 469 and 13 u from the old (median), half of
# them with the old man in sight the row before (he dropped out of the filtered sight list for a tick)
AIR_BOMBER_SWITCH_R = 9.0
AIR_STUCK_OUT = 15.0   # s: (custom, Nov 19) a pilot still this long low down, no enemy seen in 5 s, gets out (Bot.drive)
# (custom, Nov 19) a pilot with no man in sight and none of its run kept flies its run at the nearest enemy its beliefs
# hold from the last AIR_HUNT_S (radar, a teammate's callout, a sound) within AIR_HUNT_R (Bot.air_hunt). In
# tools/banshee_sim.py's Boneyard games a Demon pilot saw nobody 80% of its flying while it held ~4 such beliefs, exact to
# 0.1 u, and flew its trip: 68% of the men stood on open sky where a Banshee could see them, 7% were in its sight
AIR_HUNT_S, AIR_HUNT_R = 3.0, 60.0
# (custom, Nov 19) a man out of sight whose run needed air_guard's recovery (stuck, boxed in) in the last AIR_BAN_REC s is
# let go AIR_BAN_S (air_keep / air_hunt): tools/banshee_sim.py pilots after unseen men into the scaffolding west of
# Boneyard's middle (256-272, 84-100, the soft kill 1 u over them) sat boxed in 190-370 s of a ride
AIR_BAN_REC, AIR_BAN_S = 3.0, 8.0
# (custom, Nov 19) a pilot's new run goes at the man nearest by distance + AIR_CROWD_W u per other enemy within AIR_CROWD_R
# of him (known in the last 2 s: Bot.air_pick), and a Banshee that lost AIR_HOT_LOSS of its body in the last AIR_HOT_S
# with AIR_HOT_MEN or more in sight breaks off AIR_HOT_OUT s, away from them (air_pass). tools/banshee_sim.py, Boneyard:
# a Demon's first runs dived into Normal's whole team at its spawn, 4-8 of them with a line to it, 100-150 of its 2200
# body a second, dead at 27-36 s with 1-3 kills
AIR_CROWD_R, AIR_CROWD_W = 10.0, 12.0
AIR_CROWD_MAX, AIR_CROWD_OFF = 3, 30.0   # (custom, Nov 19) a bunch: a bomb run only, off within this far (air_pass)
AIR_BUNCH_MATE, AIR_HOLD_R = 25.0, 8.0   # (custom, Nov 19) a bunch with none of ours this near: held off, round ours
AIR_HOT_S, AIR_HOT_LOSS, AIR_HOT_MEN, AIR_HOT_OUT = 2.0, 0.08, 3, 3.0
AIR_BOMBER_TURN = 0.6    # (custom, Nov 20) Reach Banshee's throttle turning back onto its man (air_pass), not reverse
AIR_BOMBER_TIGHT_R = 25.0   # (custom, Nov 20) u flat: a Reach bomber's pulled-back turn only on a man this near
# (custom, Nov 20) a Reach bomber's dive: air_guard's look for the ground stops this short of its man, but never under
# AIR_PULL_MIN_S of flight (a hill or a deck between still pulls it out)
AIR_BOMBER_PULL_SPARE, AIR_PULL_MIN_S = 5.0, 0.4
AIR_BOMB_NO_BOOST_R = 30.0  # (custom, Nov 25) u: a Reach bomber's dive is not boosted this near its man (air_pass)
AIR_REL_NEAR_R = 15.0       # u 3D: a kept bomb on a man still closing goes from here in, not at the first 18 u
AIR_REL_MAX_SPD = 12.0      # u/s: no bomb faster (live Spire, Nov 25: 1 kill in 14 bombs at 12 u/s or more)
AIR_REL_VIEW_S = 0.4        # s: the view on him this long, the nose swinging onto him: the bomb goes
AIR_REL_NOSE_LOOSE = 0.3    # rad: ... with the nose no further off him than this (Nov 29: a last chance after 1 s)
AIR_REL_NOSE_R = math.radians(5.0)  # rad: (Nov 26) the craft's nose this near him left/right, or the bomb is held ...
# (custom, Nov 29) ... until the look's last chance (Bot.bomb_last_chance): the view kept through the guards this near its
# end (s), he out of reach or the line this soon (s), or the view not kept, on him this long (s)
AIR_REL_LAST_EARLY, AIR_REL_LAST_LOOK, AIR_REL_LAST_S = 0.15, 0.3, 0.3
# (custom, Nov 29) a kept-bomb Reach Banshee pilot's way out of a run, every map: u flat, s (Bot.air_pass; Boneyard's
# vehicles.CLEARANCE_MAP extend / out_s, the owner's own passes there)
AIR_BOMBER_EXTEND, AIR_BOMBER_OUT_S = 13.0, 3.5
# (custom, Dec 1) a Reach Banshee pilot's own speed from its places over this window (s; Bot.air_vel), its history
# started again after a gap this long (s)
AIR_VEL_WINDOW, AIR_VEL_GAP = 0.2, 0.5
# (custom, Dec 1) a kept bomb's steady look before it goes (Bot.bomb_release): the view on him this long (s), and turning
# under this (rad/s over AIR_VEL_WINDOW, Bot.air_view_turn)
AIR_REL_SETTLE_S, AIR_REL_TURN_MAX = 0.25, math.radians(60.0)
AIR_REL_AIM_S = 0.5         # s: (Nov 26) the view on his feet this long first (Nov 29: no longer used, bomb_release)
AIR_BOMB_LEAD_CAP = 3.0     # u: (Nov 26) a Reach bomber's lead on a walking man at most (Bot.bomb_lead)
AIR_REL_WAIT_MAX = 0.6      # s: 15 u further off than this at the closing speed: no waiting for it
AIR_REL_CLOSING_MIN = 1.0   # u/s: closing slower than this, he is at his nearest: the bomb goes
AIR_REL_HOLD_MAX = 1.0      # s: the view on him this long, the range wait is over
AIR_REL_GAP = 0.25          # s: the view off him longer than this starts its clock again
AIR_REL_STEEP = 1.2         # rad: he is under the nose steeper than this when 15 u comes: he leaves the line
AIR_BOMB_MAN_R = 22.0        # u 3D: a bombable man this near is the bomber's man (Bot.air_bomb_man)
AIR_BOMB_MAN_KEEP_R = 25.0   # u 3D: once on him, kept to this far
AIR_BOMB_MAN_MIN = 4.0       # u 3D: nearer than this he is under it, past the bomb's use
AIR_BOMB_MAN_EARLY = 1.0     # s: from this long before the bomb is ready
AIR_BOMB_MAN_LINE_S = 0.3    # s: once on him, a line this recent still counts
AIR_BOMB_MAN_STEEP = math.radians(55.0)       # rad under the level from its eye to his feet: steeper, not picked
AIR_BOMB_MAN_STEEP_KEEP = math.radians(62.0)  # ... and once on him, let go past this
AIR_BOMB_MAN_AHEAD = math.radians(100.0)      # rad off the craft's heading: a new pick within this
AIR_LOOK_R = 25.0            # u: a pilot's 3D view cone reaches this far (Perception.update)
AIR_LOOK_HALF = math.radians(75.0)
AIR_DUD_PROVEN = 60.0   # s: (custom, Nov 25) an aircraft somebody was in this lately is no dud (Bot.dud_check)
AIR_BOARD_R = 1.5       # u: (custom, Nov 25) where a bot stands to get into an aircraft from its open side
                          # (live Reach Banshee boardings, four Spire matches Nov 25: the press took at 1.3-2.66 u)
AIR_BOMB_STEEP_UP = 8.0  # (custom, Nov 25) u over its man: a ready bomb's dive goes on down at him from over this (air_pass)
AIR_BOMB_HOLD_H = 4.0  # (custom, Nov 25) u over the floor: a selected bomb keeps the dive on its man down to this (air_pass)
# (custom, Nov 29) a kept bomb ready, its man in reach with a line: the view the run aimed at him is held through the
# guards (Bot.think) at most this long a man, then the guards win at least AIR_BOMB_AIM_REST s (Bot.kept_bomb_aim)
AIR_BOMB_AIM_KEEP_S = 1.0
AIR_BOMB_AIM_REST = 1.5
AIR_BOMB_LEAD_S, AIR_BOMB_LEAD_MAX = 0.3, 6.0   # (custom, Nov 25) s, u: the bomb selected this early on the way in (air_snap_bomb)
AIR_BOMB_NEAR = 3.0   # (custom, Nov 25) u: a selected bomb still goes on a man this near under its aim (bomb_lined)
AIR_BOMB_HOLD = 0.4   # (custom, Nov 20) s: a Reach bomber's selected bomb waits this long for a man under its aim (fuel_rod)
# (custom, Nov 20) u: the farthest a Reach bomber lets its bomb go (air_pass). Opening bombs from 13-16 u flat killed
# 0-1; the 2-3 kill ones came from 8-9 u flat over a bunch
AIR_BOMBER_DROP_R = 11.0
AIR_SKY_EVERY = 0.5         # (custom, Nov 20) s: a Reach bomber's recheck of the open air over a man (air_open_sky)
AIR_SKY_RAYS = (2, 80.0)    # (custom, Nov 20) clear rays of 4 needed, their angle up in degrees (air_open_sky)
AIR_OVER_R = 6.0            # (custom, Nov 20) u flat: a Reach bomber with no line to its man flies level till this near
AIR_DETOUR_PAD = 6.0        # (custom, Nov 20) u: round a no-fly box by its corners this far out (Bot.nofly_detour)
AIR_BOOST_OPEN = 20.0       # (custom, Nov 20) u open ahead for a Reach bomber's boost, ~1.5 s at 13 u/s (Bot.boost_open)

# (custom, Nov 20) a Reach bomber with nobody to go after (Bot.air_seek): AIR_SEEK_AHEAD half-unit cells ahead on the
# learned air. A run's man not seen with its own eyes for AIR_CHASE_S of the run is let go AIR_BAN_S (Bot.air_keep): one
# 197 s ride spent 54% of its rows on "out of sight, the run goes on", no kill
AIR_SEEK_AHEAD, AIR_CHASE_S = 10, 8.0
# (custom, Nov 20) its spot by their base (Bot.air_open_spots): AIR_SEEK_OPEN u open round it, AIR_SEEK_NOFLY u off a
# no-fly box, AIR_SEEK_STEP spots checked a call; held over it within AIR_SEEK_SIT u (Bot.air_seek)
AIR_SEEK_OPEN, AIR_SEEK_NOFLY, AIR_SEEK_STEP, AIR_SEEK_SIT = 12.0, 8.0, 12, 3.0
# (custom, Nov 20) its spot by their men, not their base (Bot.air_fight_mid): enemies known in the last AIR_SEEK_KNOWN
# s; a spot kept while within AIR_SEEK_KEEP u as near them as the nearest
AIR_SEEK_KNOWN, AIR_SEEK_KEEP = 15.0, 8.0
# (custom, Nov 20) a Reach bomber's pick (air_pick): AIR_BUNCH_W u nearer for each other enemy within AIR_BUNCH_R of the
# man, the bomb's blast. tools/banshee_sim.py's 17-, 15- and 14-kill games each opened with one bomb on Normal's team
# walking out of its spawn, 3-5 kills at 8 s; their kills came 13-17 u from the nearest enemy, 4-8 within 45 u
AIR_BUNCH_R, AIR_BUNCH_W = 4.0, 15.0


def fuelrod_times(game):
    """(every, fire, shot, back) for this game's bomb: Reach's measured controller rhythm, else FUELROD_*."""
    return REACH_FUELROD if game == "reach" else (FUELROD_EVERY, FUELROD_FIRE, FUELROD_SHOT, FUELROD_BACK)
RAM_ERR = {"average": 20.0, "strong": 12.0, "top": 0.0, "demon": 0.0}   # a ram's heading error, degrees at most (guide 18 2.1; Easy never rams)
BOOST_R, BOOST_CONE, BOOST_HOLD, BOOST_EVERY = 8.0, math.radians(20.0), 0.85, 3.0   # Bot.ram_boost (a skilled player's)
# (custom, Nov 14, the owner: "I want the ghost to boost when they go to run over a person ... you have to hold it
# down") a Ghost running a man down holds the boost from GHOST_SPLAT_BOOST_R, his nose within BOOST_CONE of the nose to
# start and twice that to keep it, the whole run (Bot.ram_boost splat)
GHOST_SPLAT_BOOST_R = 15.0
FLEE_D, FLEE_PROGRESS, FLEE_REST = 8.0, 0.6, 5.0   # a boarder fled by open ground FLEE_D u on; under FLEE_PROGRESS u
                                                   # in a flee: none for FLEE_REST s (Bot.drive, open_way)
BOARD_GIVE_UP, BOARD_BAN = 4.0, 20.0   # s pressing Use beside an enemy vehicle before it is left alone, and for how long
BOARD_TRY_R, BOARD_SPEED = 6.0, 3.0   # u, u/s: an enemy vehicle this near, not running at us faster, is boarded (board_check)
BOARD_UPRIGHT = 0.6   # (custom) its up vector's z at least this to be chosen (vehicles.upright is 0.5: a margin, board_check)
# the player's Scorpion board (Boneyard 20261102-192517, 544-557 s, logs/tmp/board_detail.py): its driver fought a man
# 36 u off the other way (its view 110-170 deg off the line to him), the tank under 1.5 u/s; he walked in from 11 u,
# waited 1.8-2.6 u off its front 3 s, got on from 2.3 u, and its driver was dead 1.6 s later (hits 0.55 s apart, melee
# only, no grenade), he stepped off 1 s after. A tank whose driver looks BOARD_BLIND off us is stalked from BOARD_STALK_R
BOARD_STALK_R, BOARD_BLIND, BOARD_FRONT, BOARD_MELEE_EVERY = 11.0, math.radians(90.0), 2.0, 0.55   # u, rad, u, s
TANK_FETCH_R = 25.0   # u: an enemy tank about, a launcher this near is fetched by anyone Normal and up (vehicle_mission)
IDLE_JUMP = 0.0255    # jumps a second standing about out of a fight, for nothing (times jump skill and 0.3 + jumpiness)
JUMP_SHOT = 0.2125    # chance of a jump shot at each shot (times jumpiness and jump skill; 0.16 before, 0.25 to)
OBJ_NADE = 0.85       # a grenade at a man at the objective on the way in, a second (times the grenades trait; 0.15, 0.30, 0.60: 0.99, 0.89, 1.30 a minute, Spire, the player 2.37)
NADE_RATE = 1.0       # another grenade into a long fight, a second (times the grenades trait), 3-7 s apart, from 4 u (0.55, 6 u and 4-9 s to: 1.16 a minute live on Spire, 13 of 201 presses; 62% of the fight time under 6 u; 0.07, 0.15, 0.22 on: Legendary 0.86, 1.4, 1.5 a minute to the player's 2.37)


def aims_at(e, me, within=0.4):
    """Whether player e's view points at me (within `within` rad of the line to my chest)."""
    yaw, pitch = angles_to(eye(e), me.pos + Vec(0, 0, 0.35))
    return math.hypot(wrap(yaw - e.yaw), pitch - e.pitch) < within


def vpos(v):
    """A vehicle's place as a Vec (the live game's are [x, y, z], the sim's and the tests' may be Vecs)."""
    q = v["pos"]
    return q if isinstance(q, Vec) else Vec(*q[:3])


def reach(w, game=None):
    """How far a gun's shots do anything: a sword's lunge or a hammer's swing, a shotgun's band plus its two-shot
    slack, else the top of its band. One rule for the trigger (fight) and the finishing hold (choose_weapon)."""
    if w in LUNGE:
        return LUNGE_GAME.get(game, {}).get(w, LUNGE[w])
    hi = WEAPON_RANGE.get(w, (5.0, 25.0))[1]
    return hi + SHOTGUN_SLACK if w in ("shotgun", "scattershot") else hi


def red_reticle(me, at, w, game=None):
    """A sword's or hammer's reticle is red on a man at `at`: within the weapon's reach (its autoaim range) and the view
    (me.yaw, me.pitch) within its autoaim angle of his body (the angle plus his half width, or half height, at that
    range)."""
    d = dist(me.pos, at)
    if w not in LUNGE or d > reach(w, game):
        return False
    ya, pa = angles_to(eye(me), at + Vec(0, 0, 0.35))
    d = max(d, 0.3)
    return (abs(wrap(ya - me.yaw)) <= LUNGE_ANGLE[w] + math.atan2(LUNGE_BODY, d)
            and abs(pa - me.pitch) <= LUNGE_ANGLE[w] + math.atan2(0.35, d))
# close-quarters weapons: preferred inside CLOSE over a rifle
CQ = (AUTO - {"focus_rifle"}) | {"shotgun", "scattershot", "sword", "gravity_hammer", "excavator", "flamethrower",
                                  "boltshot"}   # (the focus rifle's held beam is a long-range gun: review F4)
# weapons with a scope (guide 03 zoom column); zoomed past ZOOM_FROM units when the bot is not being hit
SCOPED = {"pistol", "sniper", "battle_rifle", "covenant_carbine", "dmr", "needle_rifle", "beam_rifle",
          "lightrifle", "binary_rifle", "focus_rifle", "rockets", "spartan_laser", "railgun"}
ZOOM_FROM = {"sniper": 6.0, "beam_rifle": 6.0, "binary_rifle": 6.0, "focus_rifle": 6.0, "rockets": 8.0,
             "spartan_laser": 8.0, "railgun": 8.0}
ZOOM_FAR = 20.0  # snipers use the second zoom level past this (guide 03: "second for Extreme band only")
SNIPERS = {"sniper", "beam_rifle", "binary_rifle", "focus_rifle"}   # sniper-type: the only scopes an Easy bot uses
LOCK_GAMES = {"h2", "h2a", "h4"}   # rockets lock on a vehicle held in the reticle (guide 03; Reach: air only)
# guns that kill vehicles (guide 04 counters on foot: rockets, laser, missile pod, plasma launcher, fuel rod, and the
# plasma pistol's EMP in Halo 2, 3 and Reach): what the Grenadier fetches when an enemy vehicle is about, what every
# bot brings out against one (choose_weapon), what loadouts.py asks for after a vehicle kill
ANTI_VEHICLE = {"plasma_pistol", "rockets", "spartan_laser", "plasma_launcher", "grenade_launcher", "railgun",
                "sticky_detonator", "fuelrod", "missile_pod", "incineration_cannon"}
# a driver breaks off when one of these is aimed at it, and keeps away from a man with an EMP gun (guide 17 §4.6; EMP
# stops engines from Halo 3 on, Reach's grenade launcher on a held detonation)
VEHICLE_KILLERS = {"rockets", "spartan_laser", "plasma_launcher", "missile_pod", "railgun", "fuelrod",
                   "incineration_cannon"}
EMP_GUNS = {"plasma_pistol", "grenade_launcher"}
EMP_GAMES = {"h3", "odst", "reach", "h4"}
# games where the magnum is a real gun (guide 03: Reach's 5-shot kill, Halo 4's 6), the AR a fair one (Reach: the
# plasma repeater is the Elites' assault rifle; the plasma pistol is the weakest gun in the game, kept for its
# overcharge: the repeater had no rank or band row, read as a 2 u gun, and the pistol won every fight past 4 u)
# (Reach's needle_rifle 3.5, the DMR's, was 3.0: custom, Nov 12, NEEDLE_OVER_DMR)
# (Reach's grenade_launcher / concussion_rifle 3.5, were 3.0 / 2.8, Halo 4's concussion_rifle 3.6: custom, Nov 12, the
# rifle's beside them and no higher (OVER_AR_GUNS). At 3.6 in Reach and 3.85 in Halo 4 the pull of their rank took most of
# a power gun's: carrying one with a rifle, a sniper, fuel rod, hammer, Railgun or SAW lying there was left)
RANK_GAME = {"reach": {"dmr": 3.5, "needle_rifle": 3.5, "focus_rifle": 3.6, "grenade_launcher": 3.5, "concussion_rifle": 3.5, "magnum": 2.6, "assault_rifle": 2.2, "plasma_repeater": 2.3, "plasma_pistol": 1.0}, "h4": {"magnum": 2.2, "assault_rifle": 2.6,
             # (custom, the owner's Halo 4 power-weapon order, 2026-11-08)
             "incineration_cannon": 5.0, "sniper": 5.0, "beam_rifle": 5.0, "rockets": 4.9, "binary_rifle": 4.8,
             "spartan_laser": 4.5, "railgun": 4.2, "fuelrod": 4.2, "sword": 3.8, "gravity_hammer": 3.8,
             "lmg": 4.0, "lightrifle": 3.6, "shotgun": 3.4, "scattershot": 3.4, "concussion_rifle": 3.6},
             "h3": {"magnum": 1.2}}


@dataclass
class Belief:
    pos: Vec
    vel: Vec
    t: float           # when last confirmed
    seen: bool         # in view right now
    source: str        # eyes | radar | callout | marker (custom: the CTF carrier's emblem)
    weak: bool = False  # a teammate called him cracked / one shot


@dataclass
class Order:
    role: str          # runner | escort | defender | hunter | cutoff (custom) | mid | free
    point: Vec = None
    target: int = -1
    via: tuple = ()    # waypoints to pass first (attack lane)


UPGRADE_GAIN_GAME = {"reach": 0.05}    # accepts the 0.06 gain from DMR+AR to DMR+shotgun

LEGENDARY_GRENADES = True

POST_GRENADE_RETRY = 2.0  # Retry window; the game controls weapon recovery.

SNIPER_HIT_CHANCE = {"novice": 0.10, "average": 0.25, "strong": 0.50}

def aim_height(head, is_crouched):
    if is_crouched:
        return CROUCH_HEAD if head else CROUCH_CHEST
    return 0.62 if head else 0.35

def percentage_sniper(prof, me):
    """Fixed Easy/Normal/Heroic sniper rifles only; other guns, vehicles and Scaling stay unchanged."""
    return (prof.extra is None and prof.tier in SNIPER_HIT_CHANCE
            and me.weapon == "sniper" and me.vehicle == -1)


def live_head_ray(me, target):
    """A matched Halo 4 view/head pair; never combine one live endpoint with a generic other end."""
    if (target is not None and me.vehicle == -1 and target.vehicle == -1
            and getattr(me, "view_pos", None) is not None
            and getattr(target, "view_pos", None) is not None and target.head_pos is not None):
        return me.view_pos, target.head_pos
    return None


def head_solution(me, target):
    ray = live_head_ray(me, target)
    if ray is not None:
        return ray
    # Reach's existing animated-head correction keeps its original origin. An
    # unsupported H4 shooter retains the legacy pair instead of mixing coordinates.
    head = target.head_pos if getattr(target, "view_pos", None) is None else None
    return eye(me), head or target.pos + Vec(0, 0, aim_height(True, crouched(target)))


def chest_solution(me, target):
    return eye(me), target.pos + Vec(0, 0, aim_height(False, crouched(target)))


# (custom, Nov 22, the owner: "make the Noble bots able to shoot at any part of the spartans model it sees. Legs, feet,
# head, Chest, shoulders"; "Even add like the sides tops of the heads"; "The entire outline of the spartan should be
# shootable") the parts Noble may shoot, in its order, round his whole outline as it faces him: (name, height over his
# feet standing, None: his head point and the offsets from it; to the side across the line to him, u). Crouched, the
# heights shrink as his head does
# (Nov 22, later: live Asylum 20261122-195647, Noble's rounds by the point aimed at: head / chest 78%, side of the head
# 68%, top of the head 40% (6 of 15), shoulder 24% (24 of 98), arm 29%, hand 21%: the edge points sat past the body the
# game hits. Pulled in: shoulders 0.21 -> 0.14, arms 0.25 -> 0.16, hands 0.26 -> 0.15, hips 0.14 -> 0.1, legs and
# feet 0.1 -> 0.07, the top of the head 0.07 -> 0.04 over the head point; the sides of the head as they were)
NOBLE_BODY = (("head", None, 0.0), ("top of the head", ("head", 0.04), 0.0), ("side of the head", ("head", 0.0), 0.08),
              ("side of the head", ("head", 0.0), -0.08), ("chest", 0.35, 0.0), ("shoulder", 0.47, 0.14),
              ("shoulder", 0.47, -0.14), ("arm", 0.36, 0.16), ("arm", 0.36, -0.16), ("hand", 0.24, 0.15),
              ("hand", 0.24, -0.15), ("hips", 0.22, 0.0), ("hip", 0.22, 0.1), ("hip", 0.22, -0.1),
              ("knee", 0.13, 0.07), ("knee", 0.13, -0.07), ("leg", 0.07, 0.07), ("leg", 0.07, -0.07),
              ("foot", 0.02, 0.07), ("foot", 0.02, -0.07))


def body_point(me, target, h, lat):
    """A point h over target's feet and lat to the side of the line from me to him."""
    dx, dy = target.pos.x - me.pos.x, target.pos.y - me.pos.y
    n = math.hypot(dx, dy) or 1.0
    return target.pos + Vec(-dy / n * lat, dx / n * lat, h)


# (custom, Nov 22) the outline points Perception looks for a man by (the whole outline is for the man a Noble fights:
# fight's noble_point). Every point every tick for every man in view behind cover took 38% of the brain's time in the
# simulator (4 Noble vs 4 Demon, Asylum): a spread of eight, each man's answer kept NOBLE_SIGHT_KEEP s
NOBLE_SIGHT = tuple(p for p in NOBLE_BODY if p[0] in ("side of the head", "shoulder", "hip", "knee", "foot")
                    and p[2] != 0.0)[0::1]
NOBLE_SIGHT_KEEP = 0.1


def noble_body_point(me, target, clear, points=None):
    """(name, h, lat, point) of target's first part in NOBLE_BODY order (or points) that clear(eye, point) passes;
    None: none."""
    k = CROUCH_HEAD / 0.62 if crouched(target) else 1.0
    o = eye(me)
    head = (target.head_pos.z - target.pos.z) if target.head_pos is not None else aim_height(True, crouched(target))
    for name, h, lat in (points or NOBLE_BODY):
        if h is None:
            h = head
        elif isinstance(h, tuple):
            h = head + h[1]                     # (off his head point: its top, its sides)
        else:
            h *= k
        p = body_point(me, target, h, lat)
        try:
            if clear(o, p):
                return name, h, lat, p
        except Exception:
            return None
    return None


def reach_demon_direct_fire(prof, game, me, target):
    return (game == "reach" and profiles.fixed_demon(prof)
            and (me.weapon in AUTO or me.weapon in PRECISION or me.weapon == "shotgun")
            and me.vehicle == -1 and target is not None and target.vehicle == -1)


# (custom, Nov 14) Halo 2 Demon's Battle Rifle: the trigger goes with the sight of him and the press snaps to his head
# (head_solution), like Reach's DMR. Parkerr on Midship (20261114-152922) waited on his own capped aim: the trigger was
# allowed 52% of his fight time (Halo 4 Demon 78%), fights ran 5.1 s (2.3 s) and he went 2-9. Demon only, on foot.
# The owner, the same day: Halo 2, H2A and Halo 3, every precision gun (PRECISION: BR, Carbine, Magnum, Sniper, Beam
# Rifle...). Reach and Halo 4 Demons keep their own paths (reach_demon_direct_fire, h4_demon_fire).
DEMON_SNAP_GAMES = ("h2", "h2a", "h3")


def demon_precision_snap(prof, game, me):
    return (game in DEMON_SNAP_GAMES and profiles.fixed_demon(prof) and me.weapon in PRECISION
            and me.vehicle == -1)


# Halo 4 Demon (custom, Nov 7): the owner's Warhouse and Adrift games. Halo 4 reports a body 0.38 u over its floor
# (H2A_FEET), so the generic eye (pos + 0.62) sat 0.38 u over the real view and the generic chest at the real head:
# Demons "saw" him over cover no real line crossed (369 of 1,183 seen rifle fight ticks on Adrift) and stood holding
# fire. Rounds land a tick after the press (hitscan); the view was on his head within 0.05-0.1 u at hits and misses
# alike, yet 40% of presses did no damage: a round past a head misses the whole body. A shield takes the same damage
# anywhere, so the body first and the head once it is down. The view locks onto the part every tick (lead: one tick of
# both bodies' motion), and the trigger is pressed as fast as the gun takes it (Reach's 0.4 s DMR pace left a 5-shot
# kill near 1.9 s). Halo 4 Demon on foot only; Reach, H2A and every other tier keep their own paths.
# Revised after his two Adrift 1v1s on this code (20261107-205747, -210807): firing at the body landed 1.4-1.5 BR
# rounds a second, at the head 4.9-5.6 (the BR's best is about 7.5), so rifles and pistols aim at the head again; the
# body is for automatics, the shotgun and a covered head. Halo 4's place (+0x40) sits 0.045 u ahead of and 0.054 u
# right of the model's base in his aim frame (1,626 poses, logs/h4_bot_aim_probe_2026-11-06), so the body point is
# moved onto the torso. A part fired at PART_DRY_S without a hit while the other is clear (a ledge lip the level data
# lacks: 20 presses, no damage, at a man 1.3 u below, fight at 237 s) gives way to the other for PART_FLIP_S.
# Reach Demon's direct fire shares the lead and the dry-part switch (Nov 7, his Rasu game 20261107-191109): against a man
# crossing its view at 1+ u/s, its applied view trailed him by a median 0.07 u (hits) to 0.105 u (misses), and 111 of
# its 164 missed head rounds were at such a man. One tick of lead put 67% of the missed rounds' views within 0.06 u of
# his head line (34% unled) and 83% of the hits (60%); 0.05 and 0.068 s did no better. Rounds up at a man 1+ u above
# landed 41%, down at one below 62%.
H4_SNAP = (PRECISION | AUTO | {"shotgun"}) - {"focus_rifle"}   # hitscan-like guns the view locks onto the part with
H4_TAP_R = 30.0          # u: semi-automatics are tapped at the gun's own rate within this (paced past it: bloom)
H4_HOLD_R = 20.0         # u: automatics hold the trigger within this (bursts past it, as before)
H4_CHEST_DROP = 0.16     # u: the chest point under the live head (standing head pos + 0.25 -> chest pos + 0.09)
H4_BODY_FWD, H4_BODY_LEFT = -0.015, 0.04   # u: the torso's middle from his place, in his aim frame (above)
DEMON_LEAD_S = 0.034     # s: read-to-shot lead, one brain tick of his and our own motion (Halo 4 and Reach Demon)
LEAD_VEL_MAX = 8.0       # u/s: a velocity read past this is a teleport or respawn, not motion to lead
RIDER_VEL_MAX = 25.0     # u/s: ... for a man riding a vehicle (a Warthog runs about 11 u/s, a boosted Ghost more)
PART_DRY_S, PART_FLIP_S = 0.8, 1.5   # s: pressing at one part this long without a hit on him: the other part this long
NOBLE_LEAD_ITERS = 3     # (custom, Nov 20) Noble's lead: the shot's flight to where he will be, solved this many times
NOBLE_EASE_S = 0.06      # s: Noble's swing onto a new man closes the gap with this time constant (eased in, no flick)
TURN_STEP_MAX_S = 0.05   # s: (custom, Nov 23) a bot's most turn in one update: this long at its turn speed (Bot.turn_cap)
NOBLE_LOCK_R = math.radians(1.5)    # rad: this near the point the swing ends and the view locks on him
NOBLE_HOLD_R = math.radians(20.0)   # rad: locked, a tick's move of his this big is followed exactly (more: swing again)
NOBLE_PART_HALF = 0.1    # u: (Nov 21) the aimed part's half-width; up close its angle widens the lock (Aim.noble_lock)
NOBLE_LOCK_TICKS = 2     # (Nov 21) the man's own move over this many ticks also counts as on him (the read-back lag)
NOBLE_SPRINT_RETAP = 0.4 # s: (Nov 21) a sprint still on this long after Noble's tap to end it is tapped again
NOBLE_APPLY_S = 1 / 60   # s: (Nov 21) botcore writes the action on the game's next tick (60 per s): Bot.noble_lead_s
NOBLE_LEAD_MAX = 0.15    # s: (Nov 21) a read older than this (a stall) is not led further: the lead would only guess
NOBLE_PUSH = 0.25        # Noble's fight with a man in view over its best other choice (Bot.noble_push)
NOBLE_LONG_PACE = 1.2    # Noble's precision cadence past 10 u: x the paced gap (FIRE_GAP), the bloom fully settled
# Halo 4 Demon at a rider (custom, Nov 7): his seated head (brain/live.py h4_seated_head, the owner's seat capture) from
# our live view, led like a man on foot, both parts his head (his body sits in the vehicle), and no shot where the round
# would go through the vehicle first (vehicles.hull_blocks). His Gore Valley CTF: Demons spent 44% of their on-foot fight
# time at riders and did a quarter of their on-foot damage rate there. The snapshot gives a rider his vehicle's place
# (tools/live_bots.py), so the generic aim (that place + 0.35 / 0.62, from an eye 0.4 u over the real view) put a chest
# shot into the vehicle's body and a head shot 0.22 u over its origin: under a passenger's head (0.43) or a gunner's
# (0.49-0.68). Every tier: h4_aim_point / h4_origin
H4_RIDER_HEAD = 0.24     # u: a rider's head over his vehicle's origin when his seated head is not read (the Warthog driver)
H4_RIDER_CHEST = 0.12    # u: a rider's upper chest under his head (over the Warthog's sill, 0.06)
H4_VIEW_OVER_PLACE = 0.22   # u: on foot, the live view point over the place (its base + 0.60, the place base + 0.38)


def game_vel(p):
    """(custom, Dec 1) A man's velocity over the game's own time between reads (tools/live_bots.py vel_t) on foot, as
    Noble's lead_ray reads it; the plain read (vel) took every read gap for 1/30 s: 0 on a re-read of a tick, up to 2.3x
    after a 77 ms gap. A rider's vel_t is his biped's, which does not follow the vehicle: his vel then."""
    vt = getattr(p, "vel_t", None)
    return vt if vt is not None and getattr(p, "vehicle", -1) in (None, -1) else p.vel


def lead_ray(me, target, ray, lead_s=None):
    """A (origin, point) shot ray with both ends moved on by DEMON_LEAD_S of our and his read velocity (lead_s: Noble's
    measured read-to-shot time instead, Bot.noble_lead_s)."""
    k = DEMON_LEAD_S if lead_s is None else lead_s
    mv, tv = me.vel, target.vel
    if lead_s is not None:
        # (custom, Nov 21) Noble: the velocities over the game's own time between reads (tools/live_bots.py vel_t)
        # where read; the plain one took every read gap for 1/30 s (2.3x his speed after a 77 ms gap, 0 on a re-read)
        mv = mv if getattr(me, "vel_t", None) is None else me.vel_t
        tv = tv if getattr(target, "vel_t", None) is None else target.vel_t

    def step(v, vmax):
        n = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
        return v * k if n <= vmax else Vec()
    riding = getattr(target, "vehicle", -1) not in (None, -1)
    return ray[0] + step(mv, LEAD_VEL_MAX), ray[1] + step(tv, RIDER_VEL_MAX if riding else LEAD_VEL_MAX)


def h4_rider(me, target):
    """We on foot with our live view, he seated with his seated head read (no view point: h4_seated_head)."""
    return (target is not None and me.vehicle == -1 and getattr(me, "view_pos", None) is not None
            and target.vehicle not in (None, -1) and target.head_pos is not None
            and getattr(target, "view_pos", None) is None)


def h4_demon_fire(prof, game, me, target):
    """Halo 4 Demon on foot at a man on foot whose live head / view pair is read (brain/live.py h4_spartan_pose), or at a
    rider whose seated head is (h4_rider)."""
    return (game == "h4" and profiles.fixed_demon(prof) and me.weapon in H4_SNAP
            and (live_head_ray(me, target) is not None or h4_rider(me, target)))


def h4_chest(target):
    """His chest under his live head: the torso's middle (his place moved by H4_BODY_FWD / H4_BODY_LEFT in his aim frame)
    at the head's height less H4_CHEST_DROP. A rider's: his head (his body is in the vehicle)."""
    if target.vehicle not in (None, -1):
        return target.head_pos
    c, sn = math.cos(target.yaw), math.sin(target.yaw)
    return Vec(target.pos.x + c * H4_BODY_FWD - sn * H4_BODY_LEFT, target.pos.y + sn * H4_BODY_FWD + c * H4_BODY_LEFT,
               target.head_pos.z - H4_CHEST_DROP)


def h4_wants_head(me, target):
    """The head for rifles, pistols and snipers (it landed 3-4 times the rounds the body did); the body for automatics
    and the shotgun. A rider: his head with any gun."""
    return me.weapon in PRECISION or target.vehicle not in (None, -1)


# the guns that go at a rider's vehicle, not at him: those that kill vehicles, splash, and the gun Warthogs' (seat_gun)
H4_BODY_GUNS = VEHICLE_KILLERS | SPLASH | {"gauss", "rocket_hog"}


def h4_vehicle_of(snap, p):
    return next((x for x in getattr(snap, "vehicles", ()) or () if x.get("handle") == p.vehicle), None) \
        if p is not None and p.vehicle not in (None, -1) else None


def h4_aim_point(target, snap, gun, head, me=None):
    """Halo 4, every tier: the real point a shot at this man goes to, no height to add (Aim.step target_point), or
    None. A rider: his seated head (brain/live.py h4_seated_head; else his vehicle's origin + H4_RIDER_HEAD) or the upper
    chest under it; a gun that kills vehicles or splashes (H4_BODY_GUNS): his vehicle's body, its origin (a tank's rear
    from behind its beam, as weak_point). A man on foot: his live head or torso (h4_chest), else his place's own
    heights (the view's)."""
    if target is None:
        return None
    if target.vehicle not in (None, -1):
        v = h4_vehicle_of(snap, target)
        if gun in H4_BODY_GUNS:
            if v is None:
                return None
            p, f = vpos(v), v.get("fwd")
            if (me is not None and f and math.hypot(f[0], f[1]) > 0.1 and vehicles.kind_of(v["kind"]) in vehicles.TANKS
                    and f[0] * (me.pos.x - p.x) + f[1] * (me.pos.y - p.y) < 0):
                n = math.hypot(f[0], f[1])
                return Vec(p.x - f[0] / n * 0.8, p.y - f[1] / n * 0.8, p.z)     # (behind its beam: the hatch)
            return p
        if target.head_pos is not None and getattr(target, "view_pos", None) is None:
            hp = target.head_pos
        else:
            hp = (vpos(v) if v is not None else target.pos) + Vec(0, 0, H4_RIDER_HEAD)
        return hp if head else hp - Vec(0, 0, H4_RIDER_CHEST)
    if head:
        return target.head_pos if target.head_pos is not None else target.pos + Vec(0, 0, H4_VIEW_OVER_PLACE)
    return h4_chest(target) if target.head_pos is not None else target.pos + Vec(0, 0, H4_VIEW_OVER_PLACE - H4_CHEST_DROP)


def h4_origin(me, snap, seat=None):
    """Halo 4: where our own shot leaves, the real point: on foot our live view (else our place + H4_VIEW_OVER_PLACE);
    seated, the seat's view (vehicles.h4_seat_view); None where unknown (the gunner's pivot is its own)."""
    if me.vehicle in (None, -1):
        return me.view_pos if getattr(me, "view_pos", None) is not None else me.pos + Vec(0, 0, H4_VIEW_OVER_PLACE)
    v = h4_vehicle_of(snap, me)
    if v is not None and seat == "driver":
        aim = vehicles.h4_driver_aim(v)       # (custom: a Ghost's or Banshee's camera anchor, vehicles.H4_DRIVER_AIM)
        if aim is not None:
            return aim
    return vehicles.h4_seat_view(v, seat) if v is not None and seat else None


def rider_hull_clear(snap, target, ray):
    """No vehicle body between our view and a rider's head (vehicles.hull_blocks); True for a man on foot."""
    if target is None or target.vehicle in (None, -1):
        return True
    v = next((x for x in getattr(snap, "vehicles", ()) or () if x.get("handle") == target.vehicle), None)
    return v is None or not vehicles.hull_blocks(v, ray[0], ray[1])


def h4_ray(me, target, head, lead=False):
    """(our view, his head or chest); lead: both moved on by DEMON_LEAD_S of their read velocity (lead_ray)."""
    ray = (me.view_pos, (target.head_pos if head else h4_chest(target)))
    return lead_ray(me, target, ray) if lead else ray


class Perception:
    def __init__(s, prof, rng):
        s.p, s.rng = prof, rng
        s.beliefs = {}
        s.pending = {}       # enemy id -> time recognition completes
        s.pending_gap = {}   # (custom, Nov 19) enemy id -> since when a man being noticed is out of sight (NOTICE_GAP)
        s.recognized = set()
        s.lost_at = {}
        s.dropped = {}       # enemy id -> when recognition lapsed (quick to pick up again)
        s.last_seen = {}     # enemy id -> last time our eyes had him (radar and callouts do not count)
        s.clear_at = {}      # enemy id -> last time a clear line ran from our eye to him (Bot.line_clear: no shot without)
        s.mags = {}          # enemy id -> (gun, rounds in its magazine) at the last look: his gunfire (fired)
        s.last_vitals = {}   # enemy id -> (shield, health, t) when our eyes last had him (Demon corner reads)
        s.foe_hurt = {}      # enemy id -> last time we saw his shield or body go down (his recharge clock)
        s.radar_dots = {}    # enemy id -> (pos, t, heading) of his last motion-tracker dot (Demon radar read)
        # this match's shield recharge, learned from our own shield as a player learns it: the delay from the last
        # hit to the refill starting, and the refill rate (shield share a second). REGEN_* until it has been seen
        s.regen_delay, s.regen_rate = REGEN_DELAY, REGEN_RATE

    def seen_vitals(s, e, now):
        """Our eyes have enemy e: his shield and body now, and whether they went down since the last look."""
        prev = s.last_vitals.get(e.id)
        if prev is not None and e.shield + e.health < prev[0] + prev[1] - 1e-3:
            s.foe_hurt[e.id] = now
        s.last_vitals[e.id] = (e.shield, e.health, now)

    def learn_regen(s, now, me):
        """Our own shield refilling: how long after the last hit it starts, and how fast (a respawn's jump to full and a
        death's long wait are not a refill)."""
        sh = me.shield
        prev = getattr(s, "_own_shield", None)
        s._own_shield = (sh, now)
        hurt = getattr(s, "hurt_at", None)
        if prev is None or hurt is None or sh <= prev[0] + 1e-3:
            return
        step, dt = sh - prev[0], now - prev[1]
        if step > 0.3 or not 0.0 < dt < 0.5:
            return                                   # a respawn or a gap in the reads
        if getattr(s, "_regen_from", None) != hurt:
            s._regen_from = hurt
            delay = now - hurt
            if 0.3 < delay < 10.0:
                s.regen_delay = delay if getattr(s, "_regen_seen", 0) == 0 else 0.5 * s.regen_delay + 0.5 * delay
                s._regen_seen = getattr(s, "_regen_seen", 0) + 1
        rate = step / dt
        if 0.05 < rate < 5.0:
            s.regen_rate = rate if getattr(s, "_rate_seen", 0) == 0 else 0.8 * s.regen_rate + 0.2 * rate
            s._rate_seen = getattr(s, "_rate_seen", 0) + 1

    def est_shield(s, k, now, shieldless=False):
        """Enemy k's shield (his body, without shields) now, from the last look plus the refill since his last hit at
        this match's recharge; None if never seen."""
        v = s.last_vitals.get(k)
        if v is None:
            return None
        if shieldless:
            return v[1]
        sh, t = v[0], v[2]
        # (no hit seen on him: the clock from our last look, the latest his last hit can have been to our knowledge)
        start = s.foe_hurt.get(k, t) + s.regen_delay
        return sh if now <= start else min(1.0, sh + s.regen_rate * (now - start))

    def radar_heading(s, k, pos, now):
        """Demon: the way a dot is moving, from its successive positions on the tracker (a good player reads
        the dot's drift, not a game velocity). Smoothed; a dot gone over RADAR_TRACK_GAP s starts fresh."""
        prev = s.radar_dots.get(k)
        heading = Vec()
        if prev is not None and 1e-3 < now - prev[1] <= RADAR_TRACK_GAP:
            dt = now - prev[1]
            inst = Vec((pos.x - prev[0].x) / dt, (pos.y - prev[0].y) / dt, 0.0)
            old = prev[2]
            heading = Vec(0.5 * old.x + 0.5 * inst.x, 0.5 * old.y + 0.5 * inst.y, 0.0) if old.flat() > 0 else inst
        s.radar_dots[k] = (pos, now, heading)
        return heading

    def fired(s, e):
        """Did enemy e fire since the last look? His magazine went down with the same gun in hand (live games read
        every player's magazine; -1 unknown: never)."""
        i = e.weapons.index(e.weapon) if e.weapon in e.weapons else -1
        mag = e.mag[i] if 0 <= i < len(e.mag) else -1
        last = s.mags.get(e.id)
        s.mags[e.id] = (e.weapon, mag)
        return mag >= 0 and last is not None and last[0] == e.weapon and mag < last[1]

    def react_time(s, peripheral, d=99.0, *, peripheral_multiplier=1.6):
        t = s.p.reaction * math.exp(s.rng.gauss(0, 0.25))  # log-normal around the tier median
        if d < 3.0 and s.p.reaction > HANDS["reaction"]:
            t *= HANDS["reaction"] / s.p.reaction   # Easy: a man in its face, at a human's speed
        return t * (peripheral_multiplier if peripheral else 1.0)

    def hurt_by(s, now, me, snap, los=None):
        """Shot by someone we do not see: like the HUD's damage arc, the bot learns roughly where
        from. The attacker is the enemy aiming at us (smallest angle between its aim and the line
        to us); within 0.25 rad it becomes a belief to turn toward and recognition is quick."""
        hp = me.shield + me.health
        loss = getattr(s, "last_hp", hp) - hp
        hurt = loss > 0.01
        s.last_hp = hp
        if not hurt:
            return None
        s.losses = [x for x in getattr(s, "losses", []) if now - x[0] < 2.0] + [(now, loss)]   # damage taken lately
        s.hurt_at = now
        best, best_off = None, 0.25
        loose, loose_off = None, 0.7
        for e in snap.players:
            if e.team == me.team or not e.alive or dist(e.pos, me.pos) > SIGHT_RANGE:
                continue
            yaw, pitch = angles_to(eye(e), me.pos + Vec(0, 0, 0.35))
            off = math.hypot(wrap(yaw - e.yaw), pitch - e.pitch)
            if off < best_off:
                best, best_off = e, off
            elif off < loose_off and dist(e.pos, me.pos) < 35.0:
                loose, loose_off = e, off
        # nobody aiming within 0.25 rad (a shooter leading us or aiming high, a burst's spread): the man aiming nearest
        # our way within 0.7 rad, found a little slower, as a person turns to the HUD's damage arc (live Boneyard: with
        # the attribution missed, shot bots walked on to their post and a third of the first hits went unanswered)
        sloppy = best is None and loose is not None
        best = best if best is not None else loose
        if best is None:
            # nobody aiming our way at all (a grenade, splash, a vehicle's gun): the nearest enemy who can see us, else
            # the nearest one, found slower still, as a person turns to the HUD's damage arc (live Spire: 25 of 31
            # unanswered first hits had no enemy aiming at the bot, and the bot kept walking to its post)
            near = [e for e in snap.players if e.team != me.team and e.alive and dist(e.pos, me.pos) < 30.0]
            seeing = [e for e in near if los is not None and los(e.pos, me.pos)]
            best = min(seeing or near, key=lambda e: dist(e.pos, me.pos), default=None)
            sloppy = best is not None
        if best is not None:
            burst = best.id != getattr(s, "attacker_id", None) or now - getattr(s, "attacker_t", -9.0) > 1.0
            if burst:
                # a new shooter (or a new burst): a person notices who it is in about his reaction time, off to the
                # side (Bot.shot_by_other; live Spire: half the Legendary bots turned in 0.0-0.11 s, the player 0.40)
                # (custom, Nov 12) Easy, Normal, Heroic: by the damage arc, no off-to-the-side delay (profiles.arc_spot)
                s.attacker_notice = now + s.react_time(not profiles.arc_spot(s.p)) * (1.4 if sloppy else 1.0)
                if not sloppy and best.weapon not in BLAST:
                    s.shot_line = (best.pos, me.pos, now)   # a round's line to us, a burst once (Bot.plan: learned)
            s.attacker_id, s.attacker_t = best.id, now   # who is hurting us (decide: turn on him)
            if not sloppy:
                # aiming straight at us as his shot landed: he has a line to us (Perception.update). Only for a first hit
                # out of nowhere: not while fighting a man in sight (Easy's tunnel vision, a turn on a second shooter is
                # Bot.shot_by_other's), nor from the man just fought who broke sight (the fight's own memory chases him)
                sure = getattr(s, "attacker_sure", (None, -9.0))
                answering = sure[0] == best.id and now - sure[1] < 1.5
                engaged = (any(k != best.id for k in s.visible_enemies())
                           or now - s.last_seen.get(best.id, -9.0) < 1.0)
                if answering or not engaged:
                    s.attacker_sure = (best.id, now)
        if best is not None:
            # a man known from before but not in sight now hurts us: where he shoots from now, to turn to (only the
            # unrecognised were turned to: hit by one seen a while ago, a bot kept looking where it was. Live, three
            # Reach matches: 4-16% of first hits got no turn at all, Legendary's 16% the most, it knows the most)
            b = s.beliefs.get(best.id)
            if not b or not b.seen or now - b.t > 0.3:
                s.beliefs[best.id] = Belief(best.pos, best.vel, now, False, "hit")
        return best

    def update(s, now, me, snap, los, callouts, game=None):
        s.target_parts = {}
        terrain = getattr(los, "__self__", None)
        part_los = getattr(terrain, "target_parts", None)
        vision_mode = "see" if getattr(los, "__name__", "") == "sees" else None
        fixed_high = profiles.fixed_high(s.p)
        demon = profiles.demon_rules(s.p)
        eyes = profiles.demon_eyes(s.p)          # (custom, Nov 13) Demon's awareness: Demon and Mythic
        center_half = math.radians(90) if eyes else math.radians(50) if fixed_high else FOV_HALF
        peripheral_half = center_half if eyes else math.radians(60) if fixed_high else PERIPHERAL_HALF
        peripheral_multiplier = 1.0 if eyes else 1.5 if fixed_high else 1.6
        new_sightings = []
        s.hurt_by(now, me, snap, los)
        if demon:
            s.learn_regen(now, me)
        # (custom, Nov 10) the man carrying our flag, under his emblem: MARKER_R, or anywhere for its hunters (marker_far)
        own = (snap.flags or {}).get(me.team) if snap.mode == "ctf" else None
        marker = own.carrier if own is not None and own.state == "carried" and own.carrier not in (None, -1) else None
        marker_far = getattr(s, "marker_far", False)
        for e in snap.players:
            if e.team == me.team or not e.alive:
                s.beliefs.pop(e.id, None) if not e.alive else None
                s.recognized.discard(e.id); s.pending.pop(e.id, None); s.pending_gap.pop(e.id, None)
                continue
            d = dist(me.pos, e.pos)
            yaw, _ = angles_to(me.pos, e.pos)
            off = abs(wrap(yaw - me.yaw))
            shot = s.fired(e)
            # in view, or at arm's length anywhere (his footsteps, the edge of the screen: a man circling us is never
            # lost behind our back; the player's Reach game); a flare in the eyes: nothing. The man aiming straight at
            # us whose shot just hurt us has a line to us whatever the level data says (live Boneyard: 22 of 26
            # unanswered first hits came from men on ledges 5-6 u up that the line-of-sight model made solid, even for
            # their own aim on the bot; the bots turned their heads and never fought them)
            sure = getattr(s, "attacker_sure", (None, -9.0))
            shooting = sure[0] == e.id and now - sure[1] < 1.5 and d < 30.0
            in_view = (off < peripheral_half and d < SIGHT_RANGE or d < 2.5) and not getattr(s, "blind", False)
            look3d = False
            if not in_view and getattr(s, "air_view", False) and d < AIR_LOOK_R and not getattr(s, "blind", False):
                # (custom, Nov 25) an aircraft's pilot looking down sees the men under and beside its craft: within
                # AIR_LOOK_HALF of its view's own direction (yaw and pitch), not only the flat yaw cone
                to3 = e.pos - eye(me)
                cp3 = math.cos(me.pitch)
                c3 = (to3.x * cp3 * math.cos(me.yaw) + to3.y * cp3 * math.sin(me.yaw)
                      + to3.z * math.sin(me.pitch)) / max(to3.length(), 1e-6)
                if c3 > math.cos(AIR_LOOK_HALF):
                    in_view = look3d = True
                    s.look3d_n = getattr(s, "look3d_n", 0) + 1
            if (in_view and part_los is not None and me.vehicle == -1 and e.vehicle == -1
                    and me.weapon not in SPLASH and me.weapon not in CHARGE and me.weapon not in LUNGE):
                stance = crouched(e)
                parts = part_los(me.pos, e.pos, eye(me).z - me.pos.z,
                                 aim_height(False, stance), aim_height(True, stance), mode=vision_mode)
                ray = live_head_ray(me, e)
                if e.head_pos is not None and reach_demon_direct_fire(s.p, game, me, e):
                    ray = head_solution(me, e)
                if ray is not None and getattr(terrain, "point_los", None) is not None:
                    # (Halo 4 Demon: the chest from the real view too, not the generic pair 0.38 u over both bodies)
                    chest = (terrain.point_los(*h4_ray(me, e, False), mode=vision_mode)
                             if h4_demon_fire(s.p, game, me, e) else parts[0])
                    parts = (chest, terrain.point_los(*ray, mode=vision_mode))
                s.target_parts[e.id] = parts
                line = any(parts)
                if not line and profiles.fixed_noble(s.p) and getattr(terrain, "point_los", None) is not None:
                    # (custom, Nov 22) Noble sees a man by any part of him that shows (NOBLE_SIGHT), kept a moment
                    seen_by = s.__dict__.setdefault("noble_sight", {})
                    c = seen_by.get(e.id)
                    if c is None or now - c[0] > NOBLE_SIGHT_KEEP or (c[1] - e.pos).flat() > 0.3 \
                            or (c[2] - me.pos).flat() > 0.3:
                        got = noble_body_point(me, e, lambda a_, p_: terrain.point_los(a_, p_, mode=vision_mode),
                                               NOBLE_SIGHT) is not None
                        c = seen_by[e.id] = (now, e.pos, me.pos, got)
                    line = c[3]
            elif (in_view and getattr(terrain, "point_los", None) is not None
                  and h4_demon_fire(s.p, game, me, e) and h4_rider(me, e)):
                # (custom: Halo 4 Demon at a rider: what it can shoot is his seated head from our view, past the level
                # and his vehicle's body, both parts his head (rider_hull_clear); what it sees is the vehicle he rides,
                # as before: a Ghost head on is seen though its canopy covers him)
                ray = h4_ray(me, e, True)
                head = terrain.point_los(*ray, mode=vision_mode) and rider_hull_clear(snap, e, ray)
                s.target_parts[e.id] = (head, head)
                line = head or los(me.pos, e.pos)
            else:
                line = in_view and los(me.pos, e.pos)
            if line and hull_between(snap, me, e, game):
                # (upstream 0.3.0, build 20261112-1632; custom, Nov 24: after the branches above, not in them) an
                # Elephant's hull between: no line, so no clear_at and no shot (line_clear, LINE_FRESH 0). His live
                # Sandtrap: 47% of the bots' trigger ticks at a man went through an Elephant
                line = False
            if line:
                s.clear_at[e.id] = now
            visible = in_view and (shooting or line)
            camo_miss = False
            if visible and e.camo_until > now and d > 4 and s.rng.random() < 0.9:
                visible, camo_miss = False, True     # active camo: only a shimmer, mostly missed past a few units
            if visible:
                s.pending_gap.pop(e.id, None)
                s.lost_at.pop(e.id, None)
                if e.id in s.recognized:
                    s.beliefs[e.id] = Belief(e.pos, e.vel, now, True, "eyes")
                    s.last_seen[e.id] = now
                    s.seen_vitals(e, now)
                elif e.id not in s.pending:
                    # (the man shooting us: a person finds him by the damage arc in about his usual reaction time; 0.5
                    # of it before turned Legendary onto a shooter in 0.21 s to the player's 0.40, live Spire)
                    quick = 1.0
                    if now - s.dropped.get(e.id, -9.0) < 3.0:
                        quick = min(quick, 0.35)   # the man we just lost behind a pillar: no new double take
                    side = off > center_half and not look3d   # (custom, Nov 25: a pilot's 3D cone: its middle)
                    if (side and profiles.arc_spot(s.p) and e.id == getattr(s, "attacker_id", None)
                            and now - getattr(s, "attacker_t", -9.0) < 1.5):
                        side = False   # (custom, Nov 12) the man hurting us: found by the damage arc (profiles.arc_spot)
                    reaction = s.react_time(side, d, peripheral_multiplier=peripheral_multiplier)
                    s.pending[e.id] = now + reaction * quick
                elif now >= s.pending[e.id]:
                    del s.pending[e.id]
                    s.recognized.add(e.id)
                    s.beliefs[e.id] = Belief(e.pos, e.vel, now, True, "eyes")
                    s.last_seen[e.id] = now
                    s.seen_vitals(e, now)
                    new_sightings.append(e)
                if e.id == marker and e.id not in s.recognized and (marker_far or d < MARKER_R):
                    s.beliefs[e.id] = Belief(e.pos, e.vel, now, False, "marker")   # (not noticed yet: still his emblem)
                continue
            # not visible: lose recognition after a short grace, keep the memory
            # (custom, Nov 19, the owner's F9 "Partyland doesnt shoot at me again when he can clearly see my head": a man
            # half in view, his head over a ledge, his chest flickering behind it, is still being noticed: the notice
            # timer runs on through gaps up to NOTICE_GAP s, in view. One unseen tick dropped it: live Sword Base
            # 20261119-211332, 143.6-145 s, a Demon 7-9 u from the owner, 5-14 degrees off his view, never noticed him.
            # Not through active camo's misses (still only a shimmer) nor once he is out of the view)
            if e.id in s.pending:
                gap0 = s.pending_gap.setdefault(e.id, now)
                if camo_miss or not in_view or now - gap0 > NOTICE_GAP:
                    s.pending.pop(e.id, None)
                    s.pending_gap.pop(e.id, None)
            else:
                s.pending_gap.pop(e.id, None)
            if e.id in s.recognized:
                s.lost_at.setdefault(e.id, now)
                if now - s.lost_at[e.id] > 1.2:    # a strafe or a jump out of view is not forgetting
                    s.recognized.discard(e.id)
                    s.dropped[e.id] = now
            b = s.beliefs.get(e.id)
            if b:
                b.seen = False
            if e.id == marker and (marker_far or d < MARKER_R):
                s.beliefs[e.id] = Belief(e.pos, e.vel, now, False, "marker")
                continue        # (exact: no rougher radar dot or gunfire guess over it)
            # motion tracker (if the match settings show him enemies): moving, not crouched, in range; skill decides
            # whether it is noticed
            moving = e.vel.flat() > 0.6 and not e.crouching
            tracked = me.tracker and d < RADAR_RANGE and not getattr(s, "jammed", False)
            # Demon (and Mythic: demon_eyes): unsuppressed fire shows on the tracker too, standing or crouched (Halo's red
            # dot on firing)
            dot = tracked and (moving or (eyes and shot))
            if dot and (eyes or s.rng.random() < s.p.radar * 0.15):
                # Demon reads which way the dot drifts (radar_heading); the other tiers see a dot, no heading
                heading = s.radar_heading(e.id, e.pos, now) if eyes else Vec()
                s.beliefs[e.id] = Belief(e.pos, heading, now, False, "radar")
                if eyes:
                    continue        # the dot is exact: no rougher "heard" guess over it
            # his gunfire within earshot: about where the shots came from, a belief look_point pre-aims toward. Not over
            # a hit a moment ago (that turns the bot on its shooter); Easy (aware 0) does not listen for it
            b = s.beliefs.get(e.id)
            if (shot and d < HEAR_RANGE and s.rng.random() < s.p.aware
                    and not (b is not None and b.source == "hit" and now - b.t < 1.5)):
                jit = Vec(s.rng.gauss(0.0, 1.0), s.rng.gauss(0.0, 1.0), 0.0)
                s.beliefs[e.id] = Belief(e.pos + jit, Vec(), now, False, "heard")
        for c in callouts if s.p.teamwork > 0 else ():   # teammates' callouts: the zone only, no velocity
            # (Easy, teamwork 0, plays for itself and does not listen)
            if c.kind == "flag_taken" or c.speaker == me.id or now < c.avail.get(me.id, c.t_heard):
                continue            # not understood yet (listener timing, research 07)
            k = ("callout", c.zone)
            if k not in s.beliefs or s.beliefs[k].t < c.t_event:
                s.beliefs[k] = Belief(c.pos_said, Vec(), c.t_event, False, "callout",
                                      weak=c.kind in ("cracked", "one_shot"))
        for k in [k for k, b in s.beliefs.items() if now - b.t > s.p.memory]:
            del s.beliefs[k]
        present = {p.id for p in snap.players}
        for k in [k for k in s.beliefs if isinstance(k, int) and k not in present]:
            del s.beliefs[k]                # gone from the game (a hologram that died, a player who left):
            s.recognized.discard(k)         # a "seen" belief of nobody crashed decide()
        return new_sightings

    def visible_enemies(s):
        return [k for k, b in s.beliefs.items() if isinstance(k, int) and b.seen and k in s.recognized]


class Aim:
    """Re-aims at a tracking interval, flicks with Fitts-law timing, overshoots sometimes,
    leads imperfectly and tightens while it stays on one target (focus)."""

    def __init__(s, prof, rng):
        s.p, s.rng = prof, rng
        s.precision = profiles.precision_profile(prof)
        s.active_profile = prof
        s.next_sample = 0.0
        s.goal = None          # (yaw, pitch) the hand is moving toward
        s.flick = None         # (start_yaw, start_pitch, goal_yaw, goal_pitch, t0, dur)
        s.err = (0.0, 0.0)
        s.target = None
        s.focus = 0.0

    def step(s, now, dt, me, target_id, tpos, tvel, aim_head, gun=None, origin=None, crouched=False, precise=False,
             target_point=None, protected=False, splash_at_feet=True, shot_speed=None):
        # shot_speed: (custom, Nov 15) its shot's own speed (u/s) where it is not the gun's (Reach's Ghost bolts);
        # gun: what the shot comes out of when it is not the gun in hand (a vehicle's turret: vehicles.GUNNER_GUN);
        # origin: where that shot leaves (vehicles.gun_height), else the eye; crouched: the target is (his head and
        # chest lower: core.CROUCH_HEAD, CROUCH_CHEST)
        p = s.precision if protected else s.p
        if p is not s.active_profile:
            s.next_sample, s.flick = 0.0, None
        s.active_profile = p
        unerring = profiles.fixed_demon(s.p) or (protected and profiles.protected_aim(s.p))   # (Blind: its own hands)
        if precise and target_id is not None:
            # The percentage roll, rather than human aim error, controls these shots.
            point = target_point if target_point is not None else tpos + Vec(0, 0, aim_height(True, crouched))
            s.target, s.goal, s.flick = target_id, angles_to(origin or eye(me), point), None
            return s.goal
        if target_id is not None and profiles.fixed_noble(s.p):
            return s.noble_lock(now, me, target_id, tpos, tvel, aim_head, gun, origin, crouched, target_point,
                                splash_at_feet, shot_speed, dt)
        if target_id != s.target:
            s.target, s.focus = target_id, 0.0
        s.focus = min(1.0, s.focus + dt / 1.5)
        # The hand tracks the target every tick (where it is now); what is re-judged only at the
        # tier's sampling interval is the read of its velocity, the lead and the error. A stale
        # velocity read is what makes a juke work; a stale *position* (shooting where the target
        # was 0.1-0.3 s ago) missed strafing targets nearly always (live traces).
        sample = now >= s.next_sample
        if sample:
            s.next_sample = now + p.track * s.rng.uniform(0.8, 1.2)
            s.v_est = tvel
            # Demon and protected head/turret aim keep the prior precise leading policy.
            s.lead_k = p.lead if unerring else p.lead * s.rng.uniform(0.6, 1.2)
            spread = p.aim_err * (1.0 - 0.7 * s.focus)
            s.err = (s.rng.gauss(0, spread), s.rng.gauss(0, spread * 0.6))
        d = dist(me.pos, tpos)
        gun = gun or me.weapon
        lead_t = d / (shot_speed or PROJECTILE_SPEED.get(gun, 360.0))   # flight time of this gun's shot
        # lead: bullet flight plus the ~0.05 s from our read of the game to the shot leaving;
        # explosives at the feet (the splash still kills a near miss), else chest or head
        h = 0.05 if gun in SPLASH and splash_at_feet else aim_height(aim_head, crouched)
        aim_pt = tpos + getattr(s, "v_est", tvel) * ((lead_t + 0.05) * getattr(s, "lead_k", p.lead)) + Vec(0, 0, h)
        if target_point is not None:
            aim_pt = target_point + getattr(s, "v_est", tvel) * ((lead_t + 0.05) * getattr(s, "lead_k", p.lead))
        # from where our eye is when the shot leaves: a person's hand follows his own strafe without thinking.
        # Uncounted, bots moving fast sideways hit 25% to 31% standing, and Legendary, always strafing, hit
        # 40% in the sim to Easy's 52%
        own_lead = 0.0 if unerring else 0.05
        gy, gp = angles_to((origin or eye(me)) + me.vel * own_lead, aim_pt)
        gy, gp = gy + s.err[0], gp + s.err[1]
        # how fast the aim point swings (a man crossing): the hand trails it by about rate x lag (on_target)
        prev = getattr(s, "goal_prev", None)
        s.goal_rate = abs(wrap(gy - prev[0])) / max(now - prev[1], 1e-3) if prev and 0 < now - prev[1] < 0.2 and             target_id == s.target else 0.0
        s.goal_prev = (gy, now)
        if sample:
            delta = math.hypot(wrap(gy - me.yaw), gp - me.pitch)
            # a flick: ballistic move, maybe overshoot, then corrections follow. One under way runs out
            # (re-planning it every sample restarted it slow: a man circling a bot at arm's length was
            # never caught, the error grew from 0.01 to 1.75 rad; the player's Reach game), and it
            # lands where he will be by then (his angular speed around us), not where he was
            if (delta > 0.35 and target_id is not None      # flicks are for a target; looking around
                    and (s.flick is None or abs(wrap(gy - s.flick[2])) > 0.6)):   # turns smoothly (below)
                s.focus = 0.0
                over = 1.0 + (s.rng.uniform(0.08, 0.18) if s.rng.random() < p.overshoot else 0.0)
                dur = (0.06 + 0.07 * math.log2(1 + delta / 0.05)) * (p.track / 0.18) ** 0.3 * p.flick   # (a person flicks
                # onto a man at up to 435 deg/s, p95 of the player's Cyberdyne acquisitions; 0.08 + 0.09 peaked near
                # 200)
                dur = max(dur, 1.5 * delta / p.turn)   # its peak speed within the turn speed (Bot.turn_cap; the smooth
                                                         # swing peaks at 1.5x its mean)
                v = getattr(s, "v_est", tvel) - me.vel
                rx, ry = aim_pt.x - me.pos.x, aim_pt.y - me.pos.y
                omega = (rx * v.y - ry * v.x) / max(rx * rx + ry * ry, 0.25)
                land = gy + omega * dur * s.lead_k / max(p.lead, 1e-3)
                s.flick = (me.yaw, me.pitch, me.yaw + wrap(land - me.yaw) * over,
                           me.pitch + (gp - me.pitch) * over, now, dur)
        s.goal = (gy, gp)
        if s.flick:
            y0, p0, y1, p1, t0, dur = s.flick
            u = min(1.0, (now - t0) / dur)
            u = u * u * (3 - 2 * u)  # smooth start and stop
            if u >= 1.0:
                s.flick = None
            return y0 + (y1 - y0) * u, p0 + (p1 - p0) * u
        gy, gp = s.goal or (me.yaw, me.pitch)
        # smooth pursuit, max turn per tick: on a target 5.4 rad/s; walking and looking around a person turns about
        # 4 rad/s (a bot used to whip 180 degrees to its route in 0.3 s and turn its back on a man it was about to
        # notice; at 2.4 rad/s it walked into corners still facing the last leg, 16% of its walking on a path faced
        # 60+ degrees off it). A hand lags the eye: it closes the gap with a ~0.09 s time constant, not 60% of it
        # every tick (the player's Cyberdyne games: bots kept the crosshair on the body 80-94% of their trigger
        # time to his 68%, tools/fluidity.py), plus a small tremor (his aim wobbles 0.23 degrees a tick while
        # tracking, theirs 0.07-0.17). Heroic and Legendary's hands are quicker (profiles.SHARP: lag 0.065 / 0.045
        # s)
        rate = (9.0 if target_id is not None else 6.5) * dt
        gain = 1.0 - math.exp(-dt / p.lag)
        if target_id is None and abs(wrap(gy - me.yaw)) > 1.2 and getattr(s, "quick_ok", False):
            rate, gain = 12.0 * dt, max(gain, 0.5)   # a new way to go behind us: one quick turn (a person swings
                                                      # 180 degrees in about 0.3 s, then walks)
        whip = getattr(s, "whip", 0.0)
        if target_id is None and whip > 0 and abs(wrap(gy - me.yaw)) > 0.2:
            # shot by a man out of view: spin to where it comes from (Legendary 18 rad/s, about 0.25 s for 180
            # degrees; the player answers a first hit in 0.17-0.56 s, Legendary took 0.7-1.4 s turning at
            # walking speed: Construct, logs/tmp/shot_case.py)
            rate, gain = (8.0 + 10.0 * whip) * dt, max(gain, 0.3 + 0.4 * whip)
        dy = max(-rate, min(rate, wrap(gy - me.yaw)))
        dp = max(-rate, min(rate, gp - me.pitch))
        fixed_high = unerring
        tremor = s.rng.gauss(0, TREMOR * (p.extra or {}).get("tremor_k", 1.0)) if target_id is not None and not fixed_high else 0.0
        return me.yaw + dy * gain + tremor, me.pitch + dp * gain + tremor * 0.5

    def noble_lock(s, now, me, target_id, tpos, tvel, aim_head, gun, origin, crouched, target_point, splash_at_feet,
                   shot_speed, dt=1 / 30):
        """(custom, Nov 20, owner: "make the noble difficulty to practically be an aimbot ... close to 100%. With all
        vehicles and all weapons that are precision based") Noble's view on the point every tick, with every gun, seat
        and vehicle that aims through step: exact angles from the shot's origin (else the eye) to the caller's point (a
        head, a chest, an explosive's feet, Halo 4's real point), led by the shot's whole flight to where he will be
        (NOBLE_LEAD_ITERS) and by the read delay (DEMON_LEAD_S) where the caller did not lead it already; no error, no
        tremor, no flick. Hitscan precision guns (PRECISION, no PROJECTILE_SPEED) lead by no flight.
        (Nov 20, the owner's Forge World report: "flick directly at the ground ... It doesn't make their aim look
        smooth") Onto a new man the view swings smoothly, eased in (NOBLE_EASE_S, within its turn speed: Demon's),
        and locks once within NOBLE_LOCK_R; locked, it follows him exactly while he stays within NOBLE_HOLD_R a tick.
        s.goal is always the exact point (the trigger waits until the view is on it: on_target)."""
        gun = gun or me.weapon
        vel = tvel if tvel is not None and tvel.length() <= RIDER_VEL_MAX else Vec()   # (a teleport or respawn read)
        delay = DEMON_LEAD_S if target_point is None or me.vehicle != -1 else 0.0   # (lead_ray / h4_ray: led on foot)
        o = origin or eye(me)
        if target_point is None:
            o = o + (me.vel if me.vel.length() <= LEAD_VEL_MAX else Vec()) * DEMON_LEAD_S
            h = 0.05 if gun in SPLASH and splash_at_feet else aim_height(aim_head, crouched)
            point = tpos + Vec(0, 0, h)
        else:
            point = target_point
        speed = shot_speed or PROJECTILE_SPEED.get(gun, None if gun in PRECISION else 360.0)
        t = delay
        for _ in range(NOBLE_LEAD_ITERS):              # the flight to where he will be, not to where he is
            t = delay + (dist(o, point + vel * t) / speed if speed else 0.0)
        s.target, s.flick, s.focus = target_id, None, 1.0
        s.goal = angles_to(o, point + vel * t)
        s.goal_rate, s.goal_prev = 0.0, (s.goal[0], now)
        dy, dp = wrap(s.goal[0] - me.yaw), s.goal[1] - me.pitch
        off = math.hypot(dy, dp)
        locked = getattr(s, "noble_on", None) == target_id
        # (Nov 21, the owner's report "Cedercare doesnt shoot while jetpacking": up close a man crossing its view moves
        # the point more each tick than NOBLE_LOCK_R, and the view read back is a tick behind, so the swing never got
        # within it: on target 30% of DMR fight ticks under 3 u live, Demon 100%) the lock takes him once the gap left
        # is no more than his own move over two ticks (NOBLE_LOCK_TICKS) plus his part's half-width at his range
        prev = getattr(s, "noble_goal_prev", None)
        moved = (min(math.hypot(wrap(s.goal[0] - prev[1][0]), s.goal[1] - prev[1][1]), NOBLE_HOLD_R)
                 if prev is not None and prev[0] == target_id else 0.0)
        s.noble_goal_prev = (target_id, s.goal)
        lock_r = max(NOBLE_LOCK_R, math.atan2(NOBLE_PART_HALF, max(dist(o, point), 0.3))) + NOBLE_LOCK_TICKS * moved
        if off <= lock_r or (locked and off <= NOBLE_HOLD_R):
            s.noble_on = target_id
            return s.goal
        s.noble_on = None                              # (a new man, or he got away from the lock: swing onto him)
        k = min(1.0 - math.exp(-max(dt, 1e-3) / NOBLE_EASE_S), s.p.turn * max(dt, 1e-3) / off)
        return me.yaw + dy * k, me.pitch + dp * k

    def lock(s, me, target_id, point, tvel, origin=None, gun=None, shot_speed=None):
        """(custom, Nov 18, owner: "I would like Mythic and Demon chain gunners to have aimbot with the warthog gunner
        seat") The exact angles from origin (else the eye) to point led by the shot's flight and the 0.05 s read delay
        (step's own lead, unerring), this tick: no error, no tremor, no turn limit, no flick. on_target reads it as the
        goal. shot_speed: (custom, Nov 25) its shot's own speed where it is not the gun's (a Reach Falcon side gun's)."""
        gun = gun or me.weapon
        o = origin or eye(me)
        lead_t = dist(o, point) / (shot_speed or PROJECTILE_SPEED.get(gun, 360.0))
        s.target, s.flick, s.focus = target_id, None, 1.0
        s.goal = angles_to(o, point + tvel * (lead_t + 0.05))
        s.goal_rate, s.goal_prev = 0.0, (s.goal[0], getattr(s, "now", 0.0))
        return s.goal

    def on_target(s, me, tpos, yaw=None, pitch=None, slack=1.0):
        """Whether the bot *thinks* it is on target: the crosshair it is sending (yaw, pitch; else its view) is
        on his body where its own (error-laden) aim plan puts him: 0.12 to each side and 0.22 up or down of
        the aim point, a Spartan's size (guide 09 4.8: no firing while still swinging on), times slack (close
        quarters: fire.) It used to allow 0.35 to the side and 0.56 up or down at any range, and fired while
        still turning onto the man missed. Whether the shot really hits is the game's business."""
        if not s.goal:
            return False
        d = max(dist(me.pos, tpos), 0.3)
        gy, gp = s.goal
        yaw, pitch = (me.yaw if yaw is None else yaw), (me.pitch if pitch is None else pitch)
        # plus the hand's steady trail behind a swinging aim point (its rate times the hand's lag, capped at one more
        # body width): a smooth pursuit never closes on a moving point, and a strong bot dead on a man crossing at 2.2
        # u/s 8 u off (0.000-0.003 rad) held fire 0.9 s, its plan's lead point 0.015 rad ahead of the hand, the window
        # 0.014 (tools/test_equipment.py part 11; logs/tmp/dbg_aim.py). The aim itself is unchanged
        trail = min(getattr(s, "goal_rate", 0.0) * s.active_profile.lag, math.atan2(0.12, d))
        return abs(wrap(gy - yaw)) < math.atan2(0.12 * slack, d) + trail and abs(gp - pitch) < math.atan2(0.22 * slack, d)

    def landing(s, now, early, target_id):
        """In the last `early` share of a flick onto this target (profiles.LOOSE: a person fires as his swing ends)."""
        return s.flick is not None and s.target == target_id and now - s.flick[4] >= (1.0 - early) * s.flick[5]


class Bot:
    def __init__(s, pid, team, profile, mapdata, rng=None):
        s.id, s.team, s.p, s.map = pid, team, profile, mapdata
        s.rng = rng or random.Random(pid)
        s.per = Perception(profile, s.rng)
        s.aim = Aim(profile, s.rng)
        s.game = game_of(mapdata.get("name", ""))
        s.kit = Kit(profile, s.game)   # equipment, abilities, powerups
        s.next_decide = 0.0
        s.goal = ("roam", None)
        s.order = Order("free")
        s.strafe_dir, s.next_strafe_flip = 1, 0.0
        s.next_fire = 0.0
        s.fired_last = False
        s.grenade_ready_at = 0.0
        s.last_killer = -1
        s.reports = []          # events for the director, drained each tick
        s.roam_point = None
        s.engaged_since = None
        s.item_err = {}         # item index -> {timer value: this bot's timing error}
        s.item_skip = {}        # item index -> skip until (stood on its spot and got nothing)
        s.item_timers = {}

    # --- director hooks
    def set_order(s, order, sure=False):
        # sure: a person's call (a honk) is answered by every bot that takes orders at all (Easy does not)
        if order.role != s.order.role and (s.p.teamwork <= 0 or not sure and s.rng.random() > s.p.teamwork):
            return  # "rogue" moment: keeps doing its own thing this round
        if order.role != s.order.role or order.via != s.order.via:
            s.via_left = list(order.via)
        s.order = order

    def objective_point(s, me):
        # a route point counts as passed when reached, or when it is behind us (we got closer to
        # the goal another way, e.g. chasing a fight); never walk back to it
        while getattr(s, "via_left", None) and (s.climb_passed(me, s.via_left[0]) if s.is_climb(s.via_left[0]) else (
                dist(me.pos, s.via_left[0]) < 5 or dist(me.pos, s.order.point) < dist(s.via_left[0], s.order.point))):
            s.via_left.pop(0)
        return s.via_left[0] if getattr(s, "via_left", None) else s.order.point

    def is_climb(s, q):
        """q is one of the map's ways up to a core on high (invasion.CLIMBS: a lift's or a man cannon's start)."""
        from . import invasion
        return any(dist(q, c) < 0.5 for c in invasion.climbs_for((s.map or {}).get("name")))

    CLIMB_PAD_WAIT = 2.5   # s: on a way up's start this long without going up, it is given up (a cannon not spawned yet)

    def climb_passed(s, me, q):
        """A way up is passed once gone up it (3 u over its start), or after CLIMB_PAD_WAIT s standing on it (1 u) without
        going up. Not 5 u short of it, nor once the bot is nearer the core than its start (the core 37 u up, the whole foot
        of the spire is nearer): both dropped every cannon before its pad (replayed on live Spire 20261106-225937: 437 of
        1072 picks dropped at once). Nor on reaching it: passed at 1 u, the bots turned for a lift before the cannon took
        them (live Spire 20261107-015605: 6 bots on a pad, 1 launched)."""
        if me.pos.z > q.z + 3.0:
            return True
        now = getattr(s, "now", 0.0)
        if (me.pos - q).flat() < 1.0:
            on = getattr(s, "climb_on", None)
            if on is None or (on[0] - q).length() > 0.5:
                s.climb_on = on = (q, now)
            return now - on[1] > s.CLIMB_PAD_WAIT
        s.climb_on = None
        return False

    def lead(s, me, snap):
        """Who an escort goes with: our carrier (a person too), else the runner the director named (Order.target)."""
        c = next((p for p in snap.players if p.team == me.team and p.has_flag and p.alive and p.id != me.id), None)
        if c is None and s.order.role == "escort" and s.order.target >= 0:
            c = snap.player(s.order.target)
            c = c if c is not None and c.alive and c.team == me.team and c.id != me.id else None
        return c

    def live_point(s, me, snap):
        """Where the order's point is now (the director re-plans every 2 s): an escort keeps ESCORT_TRAIL off its lead
        on the side away from our home (behind a carrier, between him and the chase; ahead of a runner, into their
        base first); a CTF hunter goes where our flag is. None: the order's own point."""
        o = s.order
        if o.role == "escort":
            c = s.lead(me, snap)
            if c is None:
                return None
            home = s.map["flags"].get(s.team % 2)
            theirs = (snap.flags or {}).get(1 - me.team % 2) if snap.mode == "ctf" else None
            if (not c.has_flag and theirs is not None and theirs.state == "home"
                    and 2.0 < dist(c.pos, theirs.pos) < STAGE_D and s.id % 2 == 0):
                # the runner waits for a clear base (keep_role): the lead escort goes in and clears it (guide 07, "lead
                # escort: clears the route"), 9 u on toward their flag; the other stays with the runner
                f = theirs.pos - c.pos
                return c.pos + f * (min(9.0, f.flat() - 2.0) / f.flat())
            d = c.pos - home if home is not None else Vec()
            if snap.mode == "invasion" and c.has_flag and snap.inv_delivery is not None:
                # the core / bomb run: the lead escort ahead on the way to the delivery point, the other behind (guide
                # 07: "lead escort clears the route ... rear escort kills chasers"; the CTF home means nothing here)
                d = (snap.inv_delivery - c.pos) * (1.0 if s.id % 2 == 0 else -1.0)
            if getattr(s, "_terrain", None) is None:
                from .maps import terrain
                s._terrain = terrain(s.map)
            ok = (lambda q: s._terrain.ground_ok(q.x, q.y, c.pos.z, drop=0.6) and s._terrain.los(c.pos, q))
            if snap.mode == "firefight":
                # the person's teammates: a step behind him, each its own spot, turned round him past a wall or a drop
                # (live s172-s173 Beachhead: median 0.4-1.2 u, sent onto him, the spot behind him in a wall)
                back = c.yaw + math.pi                # ten spots round him 36 degrees apart, behind him first
                turns = sorted((k * math.pi / 5 for k in range(-5, 5)), key=abs)
                good = [q for q in (c.pos + Vec(math.cos(back + a) * ESCORT_TRAIL, math.sin(back + a) * ESCORT_TRAIL, 0.0)
                                    for a in turns) if ok(q)]
                return good[s.id % 3 % len(good)] if good else c.pos
            n = d.flat()
            if n < 0.5:
                return c.pos
            side = 1.5 if s.id % 2 else -1.5          # two escorts: one each side, never one spot
            q = c.pos + Vec(d.x / n * ESCORT_TRAIL - d.y / n * side, d.y / n * ESCORT_TRAIL + d.x / n * side, 0)
            return q if ok(q) else c.pos
        if o.role == "hunter" and snap.mode == "ctf":
            f = (snap.flags or {}).get(me.team)
            if f is not None and f.state != "home":
                return f.pos
        return None

    def stage(s, me, snap, scores, pull, clear_wait=STAGE_CLEAR_WAIT, near=0.0, group=1, wait=STAGE_WAIT, need_clear=True):
        """A runner near an objective to take (their flag on its stand, a loose core or bomb) goes in with company: no
        teammate within STAGE_MATE, it waits (in cover where there is some) up to STAGE_WAIT s for one (lone pulls died
        on the stand within 6 s); with company it waits for a clear spot, STAGE_CLEAR_WAIT s at most (guide 07, Multi
        Flag setup: "the pull starts when at least two enemies are dead or more than Medium band from their flag"; live,
        Boardwalk: 3 of 6 carriers were shot within 5 u of the stand by the defender still on it). With 30 s left it
        goes anyway (One Flag: a failed run and a timeout are the same). True while it waits."""
        # (a wait under way holds until STAGE_OUT past the edge: its cover spot could lie just outside STAGE_D, and the
        # bot then went back and forth across the edge, each crossing a new wait: 18 u from their flag for minutes,
        # Boardwalk sims, one flag run in 560 s)
        out = STAGE_D + (STAGE_OUT if getattr(s, "stage_since", None) is not None else 0.0)
        if (not near < dist(me.pos, pull) < out) or (snap.time_left is not None and snap.time_left < 30):
            s.stage_since = None
            return False
        mates = sum(p.team == me.team and p.alive and p.id != me.id and dist(p.pos, me.pos) < STAGE_MATE
                    for p in snap.players)
        dead = sum(1 for p in snap.players if p.team != me.team and not p.alive)
        clear = dead >= 2 or not any(snap.time - b.t < 4.0 and dist(b.pos, pull) < BAND_EDGES[1]
                                     for k, b in s.per.beliefs.items() if isinstance(k, int))
        if mates and (clear or not need_clear):
            return False              # (the clock runs on: a defender in and out of view never holds it for ever)
        if not need_clear:
            clear_wait = wait         # (alone: it waits for company only, guarded or not)
        if group > 1 and mates >= group:
            return False              # a group goes in together, clear or not (group: the Invasion core's runners)
        s.stage_since = getattr(s, "stage_since", None) or snap.time
        if snap.time - s.stage_since >= (wait if clear else clear_wait):
            return False
        cover = s.cover_from(me, [pull])
        spot = cover if cover is not None and dist(me.pos, cover) < 5.0 and dist(cover, pull) < STAGE_D else me.pos
        for key in [key for key in scores if key[0] == "objective"]:
            scores[key] *= 0.3
        scores[("hold", spot)] = 1.3
        return True

    def keep_role(s, scores, me, snap, seen):
        """Role discipline: a defender stays within DEFEND_R of its post, an escort within ESCORT_R of our carrier, a CTF
        runner on its line to the flag (RUN_DETOUR). Fights, hunts and items past that lose weight by the tier's
        teamwork (Normal 0.55, Legendary 0.95; Easy none), unless the man is on us or the gun is dry; away from it,
        getting back outranks them. Live, Boardwalk CTF: defenders spent 0-7% of their defending time at home."""
        o, k = s.order, s.p.teamwork
        if k <= 0 or me.has_flag:
            return
        goal_pt, firm, anchored, under = None, None, False, (lambda q: False)
        core_rush = s.urgent(me, snap)
        # (in the team's blitz: director.blitz_tick)
        urgent = core_rush or s.pressing(me, snap) or getattr(s, "blitz_until", 0.0) > snap.time
        if o.role == "hunter" and snap.mode == "invasion" and o.point is not None and snap.inv_attackers != me.team:
            # the pile-on: a defender sent at the core's carrier or at a territory being taken goes there, not after
            # other men. The carrier where he is now, not where the order saw him
            c = snap.player(snap.inv_core_carrier) if snap.inv_core_carrier is not None else None
            goal_pt = c.pos if c is not None and c.alive and c.team != me.team else o.point
            strays, away = (lambda q: dist(q, goal_pt) > HUNT_R), dist(me.pos, goal_pt) > 0.5 * HUNT_R
        elif o.role == "cutoff" and o.point is not None:
            # (custom, Nov 10) a cut-off on the enemy carrier's way home (director.intercepts): it gets there and
            # holds there, fights near it, nothing far off it
            goal_pt = o.point
            strays, away = (lambda q: dist(q, goal_pt) > CUT_R), dist(me.pos, goal_pt) > 0.5 * CUT_R
        elif o.role == "screen" and o.point is not None:
            # a carry's screen (director.role_slots): it holds its spot between our carrier and their base, the chase
            # fought there, nothing far off it
            goal_pt = o.point
            strays, away = (lambda q: dist(q, goal_pt) > SCREEN_R), dist(me.pos, goal_pt) > 0.5 * SCREEN_R
        elif o.role == "defender" and o.point is not None:
            post = o.point
            # an Invasion attacker taking a territory has to stand in it (brain/invasion.py TERRITORY_R)
            r = DEFEND_R
            king = snap.mode == "king" and snap.hill is not None and dist(post, snap.hill) < 0.5
            if snap.mode == "invasion" and snap.inv_attackers == me.team and snap.inv_phase in (1, 2):
                r = min((zr for z, zr in zip(snap.inv_zones, snap.inv_zone_r) if dist(z, post) < 3.0), default=2.5)
            elif snap.mode in ("territories", "infection"):     # a zone is held from inside it (brain/modes.py)
                r = min((zr for z, zr, o in snap.obj_zones if dist(z, post) < 3.0), default=DEFEND_R)
            elif king:          # the scorer holds the hill from inside it (guide 19 KOTH-STATIC-01/02), not 15 u round it
                r = snap.hill_r or DEFEND_R
            strays, away = (lambda q: dist(q, post) > r), dist(me.pos, post) > 0.5 * r
            if snap.mode == "ctf":
                # its guns and hunts stay in its area, 10 u round its post, at every tier that keeps a role (live
                # Boardwalk, Normal / Heroic: at three of four pulls no defender was home, off 19-31 u after a gun or
                # a radar dot; the teamwork leash took off only 38% for Normal)
                firm = lambda q: dist(q, post) > 10.0
            elif king:
                firm = strays   # (guns and hunts outside the hill: a quarter)
                # KOTH-STATIC-10: "Never push one at a time. A lone pusher dies to the RING players": a man of theirs in
                # the hill, and it waits outside for company, as a CTF pull (stage)
                if any(isinstance(k, int) and snap.time - b.t < 4.0 and dist(b.pos, post) < r
                       for k, b in s.per.beliefs.items()):
                    # (with company it goes in, a hill held by theirs is never "clear": the sim's Heroic and Legendary
                    # waited outside while Easy stood on it, docs/oct31/sims.md)
                    if s.stage(me, snap, scores, post, near=r, need_clear=not KING_TAKE_IN):
                        return
                else:
                    s.stage_since = None
        elif o.role == "hunter" and snap.mode == "ctf" and s.live_point(me, snap) is not None:
            # our flag is out: its returners stay on it (the carrier, or the dropped flag), as the Invasion pile-on;
            # with no leash any committed fight or item beat the return
            goal_pt = s.live_point(me, snap)
            strays, away = (lambda q: dist(q, goal_pt) > HUNT_R), dist(me.pos, goal_pt) > 0.5 * HUNT_R
        elif o.role == "escort" and s.lead(me, snap) is not None:
            c = s.lead(me, snap).pos
            strays, away = (lambda q: dist(q, c) > ESCORT_R), dist(me.pos, c) > 0.5 * ESCORT_R
        elif o.role in ("mid", "escort") and o.point is not None and s.pressing(me, snap):
            # an attacker covering the territory from around it (director.invasion_slots: the overlooks, the escorts with
            # nobody to escort) keeps to its spot as the ones in it do: it had no leash, and items won its choices
            # (match 214711 at 295-303 s: a mid's item 1.19 over its objective 0.70)
            goal_pt = o.point
            strays, away = (lambda q: dist(q, goal_pt) > PRESS_COVER_R), dist(me.pos, goal_pt) > 0.5 * PRESS_COVER_R
        elif s.slayer_post(snap) is not None:
            # (custom, Nov 10) a Team Slayer post held from on high (ANCHOR_R): power weapons excepted, below
            goal_pt = s.slayer_post(snap)
            low = lambda q: q.z < goal_pt.z - ANCHOR_DZ
            strays = lambda q: (q - goal_pt).flat() > ANCHOR_R or low(q)
            away = (me.pos - goal_pt).flat() > 0.5 * ANCHOR_R or low(me.pos)
            anchored, under = True, low       # (a gun "on its way" on the floor under it is a drop off it, below)
        elif o.role == "runner" and snap.mode == "ctf" and o.point is not None:
            # a CTF runner keeps to its line to the flag (live: in 150 s no runner came within 8 u of their stand,
            # every closest approach a side fight or an item): RUN_DETOUR more than the straight way strays
            goal = s.objective_point(me)
            straight = dist(me.pos, goal)
            strays, away = (lambda q: dist(me.pos, q) + dist(q, goal) - straight > RUN_DETOUR), True
            theirs = (snap.flags or {}).get(1 - me.team % 2)
            if theirs is not None and theirs.state == "home" and dist(me.pos, theirs.pos) >= GRAB_R and \
                    s.stage(me, snap, scores, theirs.pos, need_clear=STAGE_NEED_CLEAR):
                away = False
            elif theirs is None or theirs.state != "home":
                s.stage_since = None
            if theirs is not None and theirs.state != "carried" and dist(me.pos, theirs.pos) < GRAB_R:
                # at the flag: no backing off to cover a step from it (GRAB_R)
                for key in [key for key in scores if key[0] == "retreat"]:
                    scores[key] *= 0.3
        elif o.role == "runner" and snap.mode == "invasion" and s.grab_point is not None:
            # the core or Breakpoint's bomb: the CTF runner's line to it, and the same pull rule, shorter (live: both
            # Breakpoint bomb carriers died 17 s on, chased by its stand's defenders; on Spire the defenders respawn on
            # the core's platform and 20 s holds 5 u off it lost the phase), never within 4 u. Without the line it
            # played free: live Spire the core lay loose 176 s and no runner came within 4.6 u of it, every nearest
            # approach a fight, a gun or a vehicle; the sim, 0 pickups in 4 x 150 s
            goal = goal_pt = s.grab_point
            straight = dist(me.pos, goal)
            strays, away = (lambda q: dist(me.pos, q) + dist(q, goal) - straight > RUN_DETOUR), True
            # (still held: three go in together, 10 s at most to gather; one by one they died on its campers)
            if s.stage(me, snap, scores, goal, clear_wait=10.0, near=4.0, group=2, wait=10.0):
                away = False
        else:
            return
        att = getattr(s.per, "attacker_id", None)
        # (the last man who shot it, only for 3 s: the id stayed until death, and defenders, escorts and territory
        # holders chased him across the map: review)
        fresh_hit = snap.time - getattr(s.per, "attacker_t", -99.0) < 3.0
        fetch = getattr(s, "fetch", None)
        for key in list(scores):
            if key in getattr(s, "mission_keys", ()) or (fetch is not None and key == ("item", fetch[0])):
                continue              # the Grenadier's anti-vehicle mission, a power weapon run: outrank its post
                                      # (an attacker on the clock is sent only for one on its way: director.press_fetch_ok)
            kind, arg = key
            if anchored and (kind == "fight" or (kind == "item" and isinstance(arg, Vec) and s.power_at(arg, snap))):
                continue              # (custom) a post fights from where it is (fight holds it there); a power gun goes
            if kind == "fight":
                b = s.per.beliefs.get(arg)
                # (in sight, or out of it a moment: a tick behind a pillar cut a defender's fight 3.27 -> 1.32 under its
                # post's 1.72, and it walked to the post with the Flood 4 u off, never shooting him: a Blood Cavern
                # Flood playtest, Nov 6 16:48)
                here = arg in seen or snap.time - s.per.last_seen.get(arg, -9.0) < GLIMPSE_S
                if b is None or (arg == att and fresh_hit) or (here and dist(me.pos, b.pos) < (4.0 if urgent else 8)):
                    continue          # on us, or right here: fight back wherever (the core at stake: only at arm's length)
                q = b.pos
            elif kind in ("hunt", "item", "hold") and isinstance(arg, Vec):
                if (kind == "item" and s.dry(me)) or (kind == "hunt" and (any(
                        b.source == "hit" and b.pos == arg for b in s.per.beliefs.values())
                        or (fresh_hit and att in s.per.beliefs and s.per.beliefs[att].pos == arg))):
                    continue          # out of rounds, or shot by a man not seen yet: that first (also one the radar
                                      # already showed: its update took the belief's "hit" mark within 0.7 s, and the
                                      # turn to him lost to the post, live Spire: 9 of 23 unanswered hits)
                q = arg
            else:
                continue
            if (kind == "item" and dist(me.pos, q) < UPGRADE_ON_WAY and not core_rush and not s.out_of_held(me, snap, q)
                    and not under(q)):
                # a gun on its way (a step or two): taken whatever its post; an attacker on the Invasion core run only
                # under the run (live Spire 20261106-185412, 456-472 s: three of seven runners detoured for guns, item
                # 1.9-2.1 over the core's 1.8-2.1; flagged: the core was not their priority)
                # (one at his feet is no detour: taken, test_spire_flags' gun 0.7 u off)
                if (urgent and snap.mode == "invasion" and snap.inv_phase == 3 and not s.dry(me)
                        and dist(me.pos, q) > PRESS_ITEM_R):
                    scores[key] *= PRESS_ITEM
                continue
            if kind == "item" and not urgent and dist(me.pos, q) < POWER_NEAR and s.power_spawn(q):
                continue              # a power weapon up near by (best_item: up by arrival): worth the step off its post
                                      # (live: power spawns won 6-13% of the decisions they showed in, the post's 1 -
                                      # 0.7 teamwork cut them to about 0.3; logs/tmp/power_items.py)
            if firm is not None and kind in ("item", "hunt") and firm(q):
                scores[key] *= 0.25
            elif strays(q):
                scores[key] *= 0.15 if urgent else 1.0 - 0.7 * k
        if away:
            pt = goal_pt or s.live_point(me, snap) or s.objective_point(me)
            if anchored and any(kind == "item" and isinstance(q, Vec) and v >= scores.get(("objective", pt), 0.0)
                                and s.power_at(q, snap) for (kind, q), v in scores.items()):
                return    # (custom) off its post for a power weapon it wants: the way back does not cut the trip short
            scores[("objective", pt)] = max(scores.get(("objective", pt), 0.0), 1.2 + 0.6 * k)

    @staticmethod
    def urgent(me, snap):
        """Invasion phase 3, defending: the core, on its stand or carried, is the whole job. Its post or its carrier
        outranks every fight but a man shooting it or at arm's length (keep_role), and no trip goes by vehicle (choose).
        Match 221404: at 383 s five of eight Elites fought attackers at the base, at 390 s four went for a Banshee there
        while he took the core; three ever came near him."""
        return snap.mode == "invasion" and snap.inv_phase == 3 and snap.inv_core is not None and snap.inv_attackers != me.team

    @staticmethod
    def pressing(me, snap):
        """Invasion, attacking, every phase: the territory being taken or the core is the whole job, as the defenders' core
        is theirs (keep_role: only a man shooting it or at arm's length is fought off its line, side trips a seventh).;
        "Spartans have no urgency at all to get to the top of the spire". Unlike urgent, it leaves the vehicles (a ride
        up is a way to the core) and the power weapon runs to the attackers. One Flag, attacking (the round's only flag
        theirs): the same (live Avalanche, round 1: the attackers spent 57% of their runner time 40-50 u off the flag by
        their own base, on vehicles, items and side fights)."""
        if snap.mode == "ctf" and ONE_FLAG_PRESS:
            f = snap.flags or {}
            return len(f) == 1 and me.team not in f
        return snap.mode == "invasion" and snap.inv_phase in (1, 2, 3) and snap.inv_attackers == me.team

    def enemy_vehicle(s, now, me, snap):
        """The nearest enemy vehicle this bot knows of: an enemy it saw or was told about (its beliefs, within its
        memory) who rides one. (where, his id) or None."""
        best = None
        for k, b in s.per.beliefs.items():
            if not isinstance(k, int) or now - b.t > s.p.memory:
                continue
            e = snap.player(k)
            if e is None or not e.alive or e.vehicle == -1 or e.team == me.team or s.air_hold(now, me, snap, k):
                continue
            d = dist(me.pos, b.pos)
            if best is None or d < best[0]:
                best = (d, b.pos, k)
        return (best[1], best[2]) if best else None

    def air_hold(s, now, me, snap, k):
        """(custom, Nov 24, the owner) Enemy k rides an enemy Banshee or Falcon (AIR_HOLD_KINDS) this bot, on foot, holds
        fire on: it has killed fewer of our team than profiles.air_hold_kills (snap.air_kills, tools/air_kills.py; None in
        the sims and tests: no hold), and none of its crew hit us in the last AIR_SELF_DEFENCE_S s."""
        table = getattr(snap, "air_kills", None)
        if not isinstance(table, dict) or me.vehicle not in (None, -1):
            return False
        need = profiles.air_hold_kills(s.p)
        e = snap.player(k) if isinstance(k, int) else None
        if need <= 0 or e is None or e.vehicle in (None, -1) or e.team == me.team:
            return False
        v = next((x for x in snap.vehicles if x.get("handle") == e.vehicle), None)
        if v is None or vehicles.kind_of(v.get("kind")) not in AIR_HOLD_KINDS:
            return False
        a = snap.player(getattr(s.per, "attacker_id", None))
        if (a is not None and a.vehicle == e.vehicle
                and now - getattr(s.per, "attacker_t", -99.0) < AIR_SELF_DEFENCE_S):
            return False                                   # (it is hitting us: we shoot back)
        return table.get(e.vehicle, {}).get(me.team, 0) < need

    def air_hold_scores(s, now, me, snap, scores):
        """(custom, Nov 24) decide's last word: no fight goal on an aircraft's crew this bot holds fire on (air_hold)."""
        for key in [k for k in scores if k[0] == "fight" and s.air_hold(now, me, snap, k[1])]:
            del scores[key]

    def anti_vehicle_gun(s, me):
        """Does it hold a loaded gun that kills vehicles (ANTI_VEHICLE; unknown ammo counts as loaded)?"""
        return any(w in ANTI_VEHICLE and (i >= len(me.ammo) or me.ammo[i] != 0) for i, w in enumerate(me.weapons))

    def explosive_source(s, now, me, snap):
        """Where to get a gun that kills vehicles: one lying on the ground in sight or close (snap.ground_weapons), or
        a spawn the bot knows (the map's items, by its map knowledge and the respawn timers best_item keeps). The
        nearest; None when it knows of none."""
        out = []
        for name, q in getattr(snap, "ground_weapons", None) or ():
            if name in ANTI_VEHICLE and (dist(me.pos, q) < 12 or s.T().los(eye(me), q + Vec(0, 0, 0.2))):
                out.append((dist(me.pos, q), q, name))
        if s.p.map_iq >= 0.15:                      # Easy knows no weapon spawns, only what it sees
            for i, it in enumerate(s.map.get("items", [])):
                if (it["name"] in ANTI_VEHICLE and it.get("reachable", True) and now >= s.item_skip.get(i, 0.0)
                        and s.item_timers.get(i, 0.0) <= now + dist(me.pos, it["pos"]) / 2.3):
                    out.append((dist(me.pos, it["pos"]), it["pos"], it["name"]))
        return min(out, key=lambda x: x[0]) if out else None

    def vehicle_mission(s, now, me, snap, scores):
        """The Grenadier's job when an enemy vehicle is about: without a gun that kills vehicles it goes for the nearest
        one it knows of (a launcher on the ground or a spawn); with one it hunts the vehicle (threat puts the crew
        first, choose_weapon brings the launcher out, the grenade logic sticks the vehicle up close). It outranks
        starting a new fight and its role's post (keep_role), not a fight it is in or a retreat to cover. The flag
        carrier keeps carrying."""
        s.mission_keys = ()
        if me.has_flag or me.vehicle not in (None, -1):    # (in a seat: no walk to a launcher)
            return
        v = s.enemy_vehicle(now, me, snap)
        if v is None:
            return
        # an enemy tank is everyone's job, Normal and up: a launcher in hand goes after it, one lying within
        # TANK_FETCH_R is fetched; the Grenadier as before for any vehicle
        e = snap.player(v[1])
        ev = next((x for x in snap.vehicles if e is not None and x["handle"] == e.vehicle), None)
        tank = ev is not None and vehicles.kind_of(ev["kind"]) in vehicles.TANKS and s.p.tactics > 0.15
        if s.p.personality != "spammer" and not tank:
            return
        if s.anti_vehicle_gun(me):
            # in sight: fight its crew (threat() puts them first); out of sight: go where it was last seen
            key = ("fight", v[1]) if v[1] in s.per.visible_enemies() else ("hunt", v[0])
            scores[key] = max(scores.get(key, 0.0), 2.3)
            s.notes.append("anti-vehicle: " + ("taking it out" if key[0] == "fight" else "hunting it"))
        else:
            src = s.explosive_source(now, me, snap) if getattr(s, "can_pickup", True) else None   # (H2A / H4: no pickups yet)
            if src is None or (s.p.personality != "spammer" and src[0] > TANK_FETCH_R):
                return
            key = ("item", src[1])
            scores[key] = max(scores.get(key, 0.0), 2.4)
            s.notes.append(f"anti-vehicle: going for the {src[2]}")
        s.mission_keys = (key,)

    def break_stalemates(s, now, me, snap, scores):
        """A fight past 6 u where nobody's shield or health has moved for STALE_S: the shots do not land (glass, a
        rail the level data lacks). It drops to a quarter of its weight so the bot's role or a better angle wins.
        Live, Boardwalk CTF: a runner shot at a man 11.8 u off and 3 u up for 40 s, neither hurt (dry_fire_check
        learns such a wall only on its third dry episode, ~30 s of fire)."""
        mine, tracks = me.shield + me.health, s.__dict__.setdefault("stale", {})
        for key in [k for k in scores if k[0] == "fight"]:
            t, b = snap.player(key[1]), s.per.beliefs.get(key[1])
            if t is None or not t.alive or b is None:
                continue
            hp, rec = t.shield + t.health, tracks.get(key[1])
            if rec is None or not b.seen or now - rec[3] > 2.0 or hp < rec[1] - 0.01 or mine < rec[2] - 0.01:
                # new, back after a break, someone got hurt, or out of sight (the committed chase: nobody can be hurt)
                tracks[key[1]] = [now, hp, mine, now]
                continue
            rec[1:] = [hp, mine, now]
            if now - rec[0] > STALE_S and dist(me.pos, b.pos) > 6.0:
                scores[key] *= 0.25

    @optional_search(lambda s, now, me, k, b: b.pos if b is not None else None)
    def guess(s, now, me, k, b):
        """Demon: where enemy k most likely is now (anticipate.predict over what belief b says), kept GUESS_KEEP s
        per trace. Every other tier: where it last knew him (b.pos), as before."""
        if not profiles.demon_rules(s.p) or b is None or s.map is None or not s.map.get("name"):
            return b.pos if b is not None else None
        if profiles.fixed_noble(s.p):
            got = s.noble_escape_guess(now, k, b)     # (custom, Nov 22: where this person goes hurt, noble_habits)
            if got is not None:
                return got
        cache = s.__dict__.setdefault("_guess", {})
        c = cache.get(k)
        if c is not None and c[0] == b.t and c[1] == b.pos and now < c[2]:
            return c[3]
        try:
            T = s.T()
        except Exception:
            T = None
        pt = anticipate.predict(T, me.pos, b, now, tracker=bool(getattr(me, "tracker", False)), radar_range=RADAR_RANGE)
        cache[k] = (b.t, b.pos, now + GUESS_KEEP, pt)
        return pt

    def corner_plan(s, now, me, b, target, tid, d, unseen, snap):
        """Demon on a man who broke sight close by. Healthy when last seen, he is baiting the chase round the corner:
        hold the angle he comes back through (a random CORNER_HOLD s), then swing wide onto it; cracked, carrying the
        objective, or running off: push. Returns ("push" | "hold" | "swing", point to move to)."""
        last = s.per.last_seen.get(tid, -9.0)
        st = getattr(s, "corner", None)
        guess = s.guess(now, me, tid, b)
        # his shield now, as a player reckons it: what it was at the last look plus the refill since (est_shield)
        est = s.per.est_shield(tid, now, snap.shieldless)
        healthy = est is None or est > (0.5 if snap.shieldless else CORNER_HEALTHY)
        carrier = target is not None and getattr(target, "has_flag", False)
        can_hold = (not carrier and me.weapon not in LUNGE and me.vehicle == -1
                    and (target is None or target.vehicle == -1))
        if st is None or st["tid"] != tid or st["lost"] != last:
            up = s.out_of_reach(me, guess, d)
            bait = can_hold and d < CORNER_NEAR and (healthy or up)
            st = s.corner = dict(tid=tid, lost=last, mode="hold" if bait else "push", up=up,
                                 why="cracked" if can_hold and d < CORNER_NEAR else "other",
                                 until=now + s.rng.uniform(*CORNER_HOLD), swing=None, swing_until=0.0)
        elif st["mode"] == "push" and st["why"] == "cracked" and healthy and d < CORNER_NEAR:
            # pushed a cracked man, and his shield is back by now: the corner is a bait again (once a break)
            st.update(mode="hold", why="recharged", until=now + s.rng.uniform(*CORNER_HOLD))
        # running off (the tracker shows him heading away, already farther than the corner): no bait, chase
        if st["mode"] != "push" and b.source == "radar" and now - b.t < 0.3 and b.vel.flat() > 1.0:
            away = (b.pos - me.pos)
            if away.flat() > CORNER_NEAR and (b.vel.x * away.x + b.vel.y * away.y) > 0:
                st["mode"] = "push"
        if st["mode"] == "push":
            return "push", guess
        # where he comes back into view; none found (we stand at the corner already, or he is up on a ledge): the
        # place he is reckoned to be stands for it
        appear = s.man_appears(me, guess) or guess
        if st["mode"] == "hold" and now >= st["until"]:
            st["mode"], st["swing_until"] = "swing", now + CORNER_SWING_S
        if st["mode"] == "hold":
            # a standoff where the corner is in sight but he cannot step out onto us at arm's length
            off = me.pos - appear
            if off.flat() >= CORNER_STANDOFF[0]:
                return "hold", me.pos
            back = appear + _flat_norm(off, me) * CORNER_STANDOFF[1]
            T = s.T()
            if T.walkable(back) and T.los(back, appear):
                return "hold", back
            return "hold", me.pos
        if st.get("up"):
            st["mode"] = "push"          # no swing onto a ledge: the chase goes round by the nav
            return "push", guess
        # swing: come onto the corner wide, a few units to the side of it, revealing it bit by bit (slicing the pie)
        if st["swing"] is None:
            T, line = s.T(), appear - me.pos
            side = Vec(-line.y, line.x, 0.0).norm() * CORNER_SWING_W
            opts = [p for p in (appear + side, appear - side) if T.walkable(p) and T.los(me.pos, p)]
            st["swing"] = max(opts, key=lambda p: dist(p, guess)) if opts else guess
        if now >= st["swing_until"] or (me.pos - st["swing"]).flat() < 1.2:
            st["mode"] = "push"
            return "push", guess
        return "swing", st["swing"]

    def stand_ground(s, now, me, snap, scores):
        """Demon (custom) does not turn its back on a man right on it: with an enemy within DEMON_STAND_R (in sight, or
        on its tracker in the last DEMON_STAND_FRESH s), no retreat to cover farther than DEMON_STAND_COVER; it fights
        him (decide's close-fight rule), or, him only on the tracker, turns to him (a hunt at his dot). The owner's
        Powerhouse games, Nov 7: Demons he killed from 5-9 u behind were retreating (Slayer7 at 49 and 152 s, Havoc94
        at 40 s). Not with the objective in hand."""
        if not profiles.demon_rules(s.p) or me.has_flag or me.vehicle != -1:
            return
        near = [(dist(me.pos, b.pos), k, b) for k, b in s.per.beliefs.items() if isinstance(k, int)
                and (b.seen or (b.source in ("radar", "hit") and now - b.t < DEMON_STAND_FRESH))]
        if not near:
            return
        d, k, b = min(near, key=lambda x: x[0])
        if d >= DEMON_STAND_R:
            return
        dropped = [key for key in scores if key[0] == "retreat" and isinstance(key[1], Vec)
                   and (me.pos - key[1]).flat() > DEMON_STAND_COVER]
        if not dropped:
            return
        for key in dropped:
            del scores[key]
        if not b.seen and not any(key[0] in ("fight", "hunt") for key in scores):
            scores[("hunt", b.pos)] = max(scores.get(("hunt", b.pos), 0.0), DEMON_STAND_SCORE)
        s.note("he is on me: no turning my back")

    def sidearm_cover(s, me, snap, seen):
        """Demon (custom) holding only sidearms (DEMON_SIDEARMS: out of a vehicle, its rifle dry) with an enemy in sight
        and none within DEMON_STAND_R: cover from them within DEMON_SIDEARM_COVER, a person's break to find a gun
        rather than a pistol's trade with a rifle. A man right on it is still fought (stand_ground, decide's
        close-fight rule). None: armed, nobody in sight, or no cover near."""
        if not profiles.demon_rules(s.p) or me.vehicle != -1 or me.has_flag or not seen or snap.mode == "race":
            return None
        guns = [w for w in getattr(me, "weapons", ()) or () if w not in ("none", "unknown")]
        if not guns or any(w not in DEMON_SIDEARMS for w in guns):
            return None
        threats = [s.per.beliefs[k].pos for k in seen if k in s.per.beliefs]
        if not threats or min(dist(me.pos, q) for q in threats) < DEMON_STAND_R:
            return None
        cover = s.cover_from(me, threats)
        if cover is None or dist(me.pos, cover) > DEMON_SIDEARM_COVER:
            return None
        s.note("only a sidearm: off to cover")
        return cover

    def mend_point(s, now, me, snap, seen):
        """Demon after winning a fight (the man it fought died within a second of its last shot) with any shield or
        body lost: into cover until both are back, wherever it is going (MEND_SCORE: over its objective, guns and
        hunts). A man right on it (decide's close-fight rule), a hit from one unseen or a radar dot at arm's length
        (the 3.2 turns on him) still win, as for a person. Ends when the shield is full and the body full or no longer
        refilling for MEND_STALL s, or after MEND_MAX s. None: not mending."""
        m = getattr(s, "mend", None)
        if not profiles.demon_rules(s.p) or me.vehicle != -1 or me.has_flag or snap.shieldless or snap.mode == "race":
            s.mend = None
            return None
        g = s.goal
        dead = snap.player(g[1]) if g[0] == "fight" and isinstance(g[1], int) else None
        won = dead is not None and not dead.alive and now - getattr(s, "last_shot_t", -9.0) <= 1.0
        hurt = me.shield < 0.99 or me.health < 0.99
        if m is None and won and hurt:
            m = s.mend = dict(t=now, kill=dead.pos, spot=None, hp=me.health, hp_t=now)
            s.note("won the fight: into cover to recharge")
        if m is None:
            return None
        if me.health > m["hp"] + 1e-3:
            m["hp"], m["hp_t"] = me.health, now                # the body still refilling
        body_done = me.health >= 0.99 or now - m["hp_t"] > MEND_STALL
        shield_done = me.shield >= 0.99 or now - getattr(s.per, "hurt_at", -99.0) > SHIELD_BACK   # (a 0 read)
        if (shield_done and body_done) or now - m["t"] > MEND_MAX or s.theft(me, snap):
            s.mend = None
            return None
        if seen and me.shield >= MEND_SEEN_SHIELD and not snap.shieldless:
            # a man in view and our shield holding: fight him first, mend after (the owner's Settlement game: 13-23% of
            # the Demons' broken-off fights went to cover with the man still in view)
            return None
        threats = [b.pos for k, b in s.per.beliefs.items() if isinstance(k, int) and now - b.t < 10.0] or [m["kill"]]
        spot = m["spot"]
        T = s.T()
        # a new man in sight with a line onto the spot: another one
        if spot is not None and any(T.los(s.per.beliefs[k].pos, spot) for k in seen if k in s.per.beliefs):
            spot = None
        if spot is None:
            spot = s.cover_from(me, threats) or s.hidden_spot(me, threats) or me.pos
            m["spot"] = spot
        return spot

    def demon_recharge(s, now, me, snap, scores, seen):
        """(custom, Nov 17, owner) Demon, hurt (within SHIELD_BACK s: past that its shield is full whatever it reads) with
        its shield under DEMON_FULL, out of every enemy's sight DEMON_RECHARGE_ARM s: it stays in cover until the shield
        is full. No fight and no hunt meanwhile, a man who comes into view included: into cover from every man known in
        the last 10 s (where it stands when hidden there already) at DEMON_RECHARGE_SCORE. A man within DEMON_STAND_R (in
        sight, or a dot under DEMON_STAND_FRESH s old) is still fought (stand_ground, the close-fight rule), and a shot in
        the last DEMON_RECHARGE_HIT s leaves it to the usual rules. Not in a vehicle, carrying, standing on a loose
        objective (stay_on), in Race or Infection, or without shields."""
        hurt = getattr(s.per, "hurt_at", -99.0)
        if (not profiles.demon_rules(s.p) or noble.skips(s.p, "recharge", getattr(s, "game", None))   # (Nov 20: Noble's tune, noble.py)
                or me.vehicle not in (None, -1) or me.has_flag or snap.shieldless
                or snap.mode in ("race", "infection") or getattr(s, "stay_at", None) is not None
                or me.shield >= DEMON_FULL or now - hurt > SHIELD_BACK):
            s.recharge_hold = s.recharge_out = None
            return
        r = getattr(s, "recharge_hold", None)
        if r is None:
            if seen:
                s.recharge_out = None          # still in his sight: the fight's own rules decide
                return
            out = getattr(s, "recharge_out", None)
            if out is None:
                s.recharge_out = out = now
            if now - out < DEMON_RECHARGE_ARM:
                return
            r = s.recharge_hold = dict(t=now, spot=None)
        if now - hurt < DEMON_RECHARGE_HIT:
            return
        if any(dist(me.pos, b.pos) < DEMON_STAND_R for k, b in s.per.beliefs.items() if isinstance(k, int)
               and (b.seen or (b.source in ("radar", "hit") and now - b.t < DEMON_STAND_FRESH))):
            return
        threats = [b.pos for k, b in s.per.beliefs.items() if isinstance(k, int) and now - b.t < 10.0]
        T = s.T()

        def open_to(p, who):
            try:
                return any(T.los(q, p) for q in who)
            except Exception:
                return False
        spot = r["spot"]
        if spot is not None and open_to(spot, [s.per.beliefs[k].pos for k in seen if k in s.per.beliefs]):
            spot = None                        # a man in view has a line onto it: another one
        if spot is None:
            if not threats or not open_to(me.pos, threats):
                spot = me.pos                  # hidden where it stands
            else:
                spot = s.cover_from(me, threats) or s.hidden_spot(me, threats) or me.pos
            r["spot"] = spot
        dropped = [k for k in scores if k[0] in ("fight", "hunt")]
        for k in dropped:
            del scores[k]
        scores[("retreat", spot)] = max(scores.get(("retreat", spot), 0.0), DEMON_RECHARGE_SCORE)
        s.note(f"shield {me.shield:.2f}: in cover until full" + (", no re-challenge" if dropped else ""))

    def demon_no_new_fight(s, now, me, snap, scores, seen):
        """(custom, Nov 18, owner: "Only start fights at full shield") Demon, hurt (within SHIELD_BACK s) with its
        shield under DEMON_FULL and in view only of men it is not fighting yet: it opens no new fight. No fight and no
        hunt; into cover from the men in view (DEMON_FRESH_COVER_R at most) at DEMON_RECHARGE_SCORE, and once out of
        their sight demon_recharge holds it there until the shield is full. The man it fights (its target, the one
        carried through a hunt or retreat, the last to hurt it) is left to the fight's own rules, as are a man within
        DEMON_STAND_R, a shot in the last DEMON_RECHARGE_HIT s, and no cover in reach (turning away in the open is a
        shot in the back). Not in a vehicle, carrying, standing on a loose objective, in Race or Infection, without
        shields, or while demon_recharge's hold already runs."""
        hurt = getattr(s.per, "hurt_at", -99.0)
        if (not seen or not profiles.demon_rules(s.p) or noble.skips(s.p, "no_new_fight", getattr(s, "game", None))
                or me.vehicle not in (None, -1)
                or me.has_flag
                or snap.shieldless or snap.mode in ("race", "infection") or getattr(s, "stay_at", None) is not None
                or me.shield >= DEMON_FULL or now - hurt > SHIELD_BACK or now - hurt < DEMON_RECHARGE_HIT
                or getattr(s, "recharge_hold", None) is not None):
            s.fresh_cover = None
            return
        mine = {s.goal[1] if s.goal[0] == "fight" else None, getattr(s, "commit_carry", None)}
        if now - getattr(s.per, "attacker_t", -99.0) <= SHIELD_BACK:
            mine.add(getattr(s.per, "attacker_id", None))
        men = [s.per.beliefs[k].pos for k in seen if k in s.per.beliefs]
        if all(s.weak(snap.player(k)) for k in seen):
            s.fresh_cover = None                # (Nov 18: only weak men in view, a low difficulty: it takes them on)
            return
        if any(k in mine for k in seen) or not men or any(dist(me.pos, p) < DEMON_STAND_R for p in men):
            s.fresh_cover = None
            return
        T = s.T()

        def open_to(p):
            try:
                return any(T.los(q, p) for q in men)
            except Exception:
                return False
        spot = getattr(s, "fresh_cover", None)
        if spot is None or open_to(spot):
            spot = s.cover_from(me, men) or s.hidden_spot(me, men)
            if spot is not None and (dist(me.pos, spot) > DEMON_FRESH_COVER_R or open_to(spot)):
                spot = None
            s.fresh_cover = spot
        if spot is None:
            return                              # nowhere to go out of his sight: the usual rules
        dropped = [k for k in scores if k[0] in ("fight", "hunt")]
        for k in dropped:
            del scores[k]
        scores[("retreat", spot)] = max(scores.get(("retreat", spot), 0.0), DEMON_RECHARGE_SCORE)
        s.note(f"shield {me.shield:.2f}: no new fight until full, into cover")

    def watchers(s, me, snap, seen):
        """The enemies in view that have it in their view: within DEMON_WATCH_R, facing within DEMON_WATCH_HALF of
        the line to it (we see him, so he has the line of sight)."""
        out = []
        for k in seen:
            e = snap.player(k)
            if e is None or not e.alive or dist(e.pos, me.pos) > DEMON_WATCH_R:
                continue
            yaw, _ = angles_to(eye(e), me.pos + Vec(0.0, 0.0, 0.35))
            if abs(wrap(yaw - e.yaw)) <= DEMON_WATCH_HALF:
                out.append(k)
        return out

    def open_dots(s, now, me, snap, seen):
        """(custom, Nov 18) {enemy: where it guesses he is} of the radar dots and team callouts (not in view, under
        DOT_BREAK_FRESH s old, within DEMON_WATCH_R) with an open line to it on the map: a man who can shoot it that it
        cannot see, the second man of a fight it is in (demon_break_second). Demon with DEMON_RADAR only."""
        if not DEMON_RADAR or not profiles.demon_rules(s.p):
            return {}
        T, out = s.T(), {}
        for k, b in s.per.beliefs.items():
            if (not isinstance(k, int) or k in seen or b.seen or b.source not in ("radar", "team")
                    or now - b.t > DOT_BREAK_FRESH or dist(me.pos, b.pos) > DEMON_WATCH_R):
                continue
            e = snap.player(k)
            if e is None or not e.alive or e.team == me.team:
                continue
            g = s.guess(now, me, k, b) or b.pos
            try:
                if T.los(g, me.pos):
                    out[k] = g
            except Exception:
                continue
        return out

    def demon_break_second(s, now, me, snap, scores, seen):
        """(custom, Nov 18, owner) A second man with eyes on it: the Demon steps out of his sight. Two or more men in
        view have it in their view (watchers): no fight and no hunt; at DEMON_BREAK_SCORE to the nearest spot within
        DEMON_BREAK_RINGS no watcher but the man it fights has a line to, one he still sees first (the 2-on-1 made a
        1v1: the retreat goes on shooting him), else one none sees. Its spot is kept DEMON_BREAK_HOLD s while it stays
        out of the others' sight. A kill about to land (finishing), a watcher within DEMON_BREAK_CLOSE, no such spot in
        reach, the recharge hold, a vehicle, carrying, a loose objective under it, Race and Infection: the usual
        rules."""
        dots = s.open_dots(now, me, snap, seen) if seen else {}   # (Nov 18: a radar dot with a line on it counts too)
        if (not profiles.demon_rules(s.p) or noble.skips(s.p, "break_second", getattr(s, "game", None))   # (Nov 20: Noble's tune)
                or len(seen) + len(dots) < 2 or me.vehicle not in (None, -1) or me.has_flag
                or snap.mode in ("race", "infection") or getattr(s, "stay_at", None) is not None
                or getattr(s, "recharge_hold", None) is not None):
            s.break_spot = None
            return
        w = [k for k in s.watchers(me, snap, seen) if not s.weak(snap.player(k))]   # (Nov 18: a weak man barely counts)
        at = {k: snap.player(k).pos for k in w}
        at.update({k: q for k, q in dots.items() if not s.weak(snap.player(k))})
        w = list(at)
        if len(w) < 2 or s.finishing(snap, seen) or any(dist(me.pos, at[k]) < DEMON_BREAK_CLOSE for k in w):
            s.break_spot = None
            return
        cur = s.goal[1] if s.goal[0] == "fight" and s.goal[1] in w and s.goal[1] in seen else None
        if cur is None:
            held = getattr(s, "commit_carry", None)
            cur = held if held in w and held in seen else None
        others = [at[k] for k in w if k != cur]
        T = s.T()

        def open_to(p, who):
            try:
                return any(T.los(q, p) for q in who)
            except Exception:
                return True
        kept = getattr(s, "break_spot", None)
        if kept is not None and now < kept[1] and not open_to(kept[0], others):
            spot = kept[0]
        else:
            spot = s.break_point(me, others, snap.player(cur).pos if cur is not None else None)
            s.break_spot = (spot, now + DEMON_BREAK_HOLD) if spot is not None else None
        if spot is None:
            return                              # nowhere out of his sight in a few steps: the usual rules
        dropped = [k for k in scores if k[0] in ("fight", "hunt")]
        for k in dropped:
            del scores[k]
        scores[("retreat", spot)] = max(scores.get(("retreat", spot), 0.0), DEMON_BREAK_SCORE)
        alone = cur is not None and open_to(spot, [snap.player(cur).pos])
        s.note(f"{len(w)} on it: out of the second man's sight" + (f", #{cur} alone" if alone else ""))

    def noble_push(s, me, snap, scores, seen):
        """(custom, Nov 20, the owner's Forge World report: four Nobles in a fight goal 1-12% of the time, "they should be
        killing me quicker") Noble on foot, not carrying, not in Race: a man in its view is fought ahead of every other
        choice (a retreat, a gun, the objective, a hunt), its tune's push over the best of them. (Nov 20, the 4v4 Asylum
        sims and the owner's three live games: pushing with Demon's back-off rules off lost to Demon 4-0 and 3-0; its
        tune, brain/noble.py, now says how hard it pushes, 0 by default, and only at push_shield or more.)"""
        st = noble.tune(getattr(s, "game", None)) if profiles.fixed_noble(s.p) else None
        if (st is None or st["push"] <= 0.0 or not seen or me.vehicle not in (None, -1) or me.has_flag
                or snap.mode == "race" or me.shield < st["push_shield"]):
            return
        fights = [k for k in scores if k[0] == "fight" and k[1] in seen]
        rest = [v for k, v in scores.items() if k[0] != "fight"]
        if not fights or not rest:
            return
        top = max(rest) + st["push"]
        for k in fights:
            scores[k] = max(scores[k], top)

    NOBLE_SPOT_WALK_S = 6.0      # s: the walk to a winning spot it gives up after (it could not get there)
    NOBLE_SPOT_BAN_S = 8.0       # s: a spot held or given up is not taken again for this long

    def noble_spot(s, now, me, snap, scores, seen):
        """(custom, Nov 20, owner: "DO ... 4", where it wins fights) Noble with nobody in view about to walk at a man it
        knows of (its top choice a hunt at a place): the best winning cell of the layout's map memory within reach
        (brain/noble.py spot_for: its kills and deaths there, a line onto where he is) is taken and held instead, its
        tune's spot_hold_s once there, then the hunt goes on. Live Nov 20 (game 2, C2IR at 61 s): it walked at a radar
        dot 7.5 u off and was shot first from where the Demon held. Not in a vehicle, carrying, Race or Infection."""
        st = noble.tune(getattr(s, "game", None)) if profiles.fixed_noble(s.p) else None
        if (st is None or not st["spots"] or seen or not scores or me.vehicle not in (None, -1) or me.has_flag
                or snap.mode in ("race", "infection")):
            s.noble_hold = None
            return
        top = max(scores, key=scores.get)
        lb = s.lore()
        if top[0] != "hunt" or not isinstance(top[1], Vec) or lb is None or not lb.trusted():
            s.noble_hold = None
            return
        bans = s.__dict__.setdefault("noble_spot_bans", {})
        h = getattr(s, "noble_hold", None)
        if h is not None and (dist(h["threat"], top[1]) > 6.0 or now > h["give_up"]
                              or (h["at"] is not None and now - h["at"] > st["spot_hold_s"])):
            bans[h["key"]] = now + s.NOBLE_SPOT_BAN_S
            h = s.noble_hold = None
        if h is None:
            T = s.T()
            got = noble.spot_for(lb, me.pos, top[1] + Vec(0.0, 0.0, 0.35), T.los,
                                 banned={k for k, t in bans.items() if t > now})
            if got is None:
                return
            h = s.noble_hold = dict(spot=got[0], rate=got[1], key=got[2], threat=top[1], at=None,
                                    give_up=now + s.NOBLE_SPOT_WALK_S)
        if h["at"] is None and (me.pos - h["spot"]).flat() < 0.8:
            h["at"] = now
        scores[("retreat", h["spot"])] = scores[top] + 0.05
        s.note(f"spot: {h['rate']:.0%} won here, held for the man ahead")

    def noble_head_height(s, look):
        """(custom, Nov 20, the owner's live report: "Staticwolf shot the ground then stared at me") Noble's eyes off a
        fight: where it looks, at the height of a standing man's eyes over the floor there (EYE), never lower. Its look
        points were chest high over a man's feet or a corner's floor (looked at from 5 u: 7 deg down) and a person's
        up and down wander came on top (-7.5 to +9 deg): live it met men 11 deg under them and swung up 0.17 s before
        the first shot. A look point with no floor found (in the air, off the nav): as it is."""
        try:
            floor = s.T().nav_z(look.x, look.y, look.z)
        except Exception:
            return look
        if floor is None or abs(floor - look.z) > 2.0:
            return look
        return Vec(look.x, look.y, max(look.z, floor + EYE))

    def noble_learn(s, now, snap):
        """(custom, Nov 20) Noble's shot learning (brain/noble.py ShotWatch): its presses resolved, hit or miss."""
        me = snap.player(s.id)
        w = getattr(s, "noble_watch", None)
        if w is not None and me is not None:
            w.resolve(now, snap, me)

    def noble_layout(s):
        return (s.map or {}).get("name")

    def noble_sighted(s, now, me, e):
        """(custom, Nov 22, the owner: "Do pre aim first") A Noble's new sighting of a man none of whom was in its own
        eyes for SIGHT_GAP s: where it stood and where he came into view (brain/noble_habits.py), a person's by name.
        On foot both, an enemy."""
        if not profiles.fixed_noble(s.p) or not noble.tune(getattr(s, "game", None))["preaim"]:
            return
        was = s.__dict__.get("noble_eyes_at", {}).get(e.id, -99.0)
        if (now - was < noble_habits.SIGHT_GAP or not e.alive or e.team == me.team or me.vehicle not in (None, -1)
                or e.vehicle not in (None, -1)):
            return
        noble_habits.add_sight(s.noble_layout(), me.pos, e.pos, None if e.is_bot else e.name)

    def noble_people(s, snap, me):
        """The persons (not bots) on the other team now, by name (noble_habits: their own habits weigh more)."""
        return tuple(p.name for p in snap.players if not p.is_bot and p.team != me.team and p.name)

    def noble_mate_on(s, now, me, k):
        """A teammate fights k now (TEAM_TARGETS, TEAM_FRESH s)."""
        if k is None:
            return False
        team = ((s.map or {}).get("name"), me.team)
        return any(j != me.id and kk == k and 0.0 <= now - t <= TEAM_FRESH
                   for j, (t, kk) in TEAM_TARGETS.get(team, {}).items())

    def noble_habits_tick(s, now, snap):
        """(custom, Nov 22) A Noble's learning each tick after its plan (brain/noble_habits.py): who is in its own eyes,
        hurt persons leaving them (where they go), its jukes' damage, its fights (focus or solo)."""
        me = snap.player(s.id)
        if me is None:
            return
        st = noble.tune(getattr(s, "game", None))
        s.noble_people_now = s.noble_people(snap, me)
        s.noble_names = {p.id: p.name for p in snap.players if not p.is_bot and p.name and p.team != me.team}
        seen_now = [k for k, t in s.per.last_seen.items() if t == now] if me.alive else []
        eyes = s.__dict__.setdefault("noble_eyes_at", {})
        for k in seen_now:
            eyes[k] = now
        lay = s.noble_layout()
        if st["habits"] and lay:
            w = getattr(s, "noble_escapes", None)
            if w is None or w.layout != lay:
                w = s.noble_escapes = noble_habits.EscapeWatch(lay)
            w.tick(now, snap, me, seen_now)
        dw = getattr(s, "noble_dodges", None)
        if dw is not None:
            dw.tick(now, me, snap)
        if st["focus_learn"]:
            fw = getattr(s, "noble_focus", None)
            if fw is None:
                fw = s.noble_focus = noble_habits.FocusWatch(getattr(s, "game", None))
            g = s.goal
            k = g[1] if g[0] == "fight" and isinstance(g[1], int) else None
            fw.tick(now, snap, me, k, k in seen_now, s.noble_mate_on(now, me, k) if me.alive else False)

    def noble_escape_guess(s, now, k, b):
        """(custom, Nov 22, the owner's #4: each person's habits) A person (not a bot) out of sight ESCAPE_GUESS_AFTER s
        or more, hurt by its reckoning (est_shield ESCAPE_SHIELD or less): where he went most, hurt, from where it last
        knew him (noble_habits.escape_to). None: a bot, healthy, not long gone, or not learned there."""
        name = getattr(s, "noble_names", {}).get(k) if isinstance(k, int) else None
        if (name is None or b.seen or now - b.t < noble_habits.ESCAPE_GUESS_AFTER
                or not noble.tune(getattr(s, "game", None))["habits"]):
            return None
        est = s.per.est_shield(k, now, False)
        if est is None or est > noble_habits.ESCAPE_SHIELD:
            return None
        got = noble_habits.escape_to(s.noble_layout(), name, b.pos)
        if got is None:
            return None
        noted = s.__dict__.setdefault("_noble_esc_noted", {})
        if noted.get(k) != b.t:
            noted[k] = b.t
            s.note(f"habit: #{k} hurt went here {got[2]:.0%} of {got[1]} times")
        return got[0]

    def noble_dodge(s, now, me, act, target):
        """(custom, Nov 22, the owner's #5: what made the shooter miss) A Noble's juke under fire, or in his sights: the
        one of noble_habits.DODGES that has cost it least (the damage taken in DODGE_WINDOW s less the damage dealt to
        the man it fights; against a person his own count weighs more), now and then another. flip: the other way, a short step; keep: on the same way, a longer run;
        crouch / jump / stop: the other way and a crouch, a jump, a short stop. Watched (noble_habits_tick). False: not
        a Noble on foot with dodge_learn on (the upstream juke)."""
        if (not profiles.fixed_noble(s.p) or me.vehicle not in (None, -1)
                or not noble.tune(getattr(s, "game", None))["dodge_learn"]):
            return False
        att = getattr(s.per, "attacker_id", None)
        k = att if att is not None and now - getattr(s.per, "attacker_t", -9.0) < 1.0 else getattr(target, "id", None)
        name = getattr(s, "noble_names", {}).get(k)
        style = noble_habits.dodge_pick(getattr(s, "game", None), s.rng, name)
        if style != "keep":
            s.strafe_dir = -s.strafe_dir
        s.next_strafe_flip = now + (s.rng.uniform(0.55, 0.9) if style == "keep" else s.rng.uniform(0.3, 0.55))
        if style == "crouch":
            s.crouch_until = now + s.rng.uniform(0.2, 0.45)
        elif style == "jump":
            act.jump = True
        elif style == "stop":
            s.strafe_pause_until = now + s.rng.uniform(0.2, 0.4)
        w = getattr(s, "noble_dodges", None)
        if w is None:
            w = s.noble_dodges = noble_habits.DodgeWatch(getattr(s, "game", None))
        w.juked(now, me, style, name, target)
        return True

    def noble_focus_lean(s, me, e):
        """(custom, Nov 22, the owner's #6) +1: a Noble's fights joined to a teammate's man have gone better at e's range,
        -1: its own fights have, 0: not known yet, or not a Noble (noble_habits.focus_lean)."""
        if (e is None or not profiles.fixed_noble(s.p)
                or not noble.tune(getattr(s, "game", None))["focus_learn"]):
            return 0
        return noble_habits.focus_lean(getattr(s, "game", None), noble_habits.focus_band(dist(me.pos, e.pos)))

    def noble_focus_scores(s, now, me, snap, scored):
        """A man a teammate fights now: his threat x FOCUS_BONUS where joining has gone better, / it where a man of its
        own has (noble_focus_lean)."""
        for k in scored:
            if not s.noble_mate_on(now, me, k):
                continue
            lean = s.noble_focus_lean(me, snap.player(k))
            if lean > 0:
                scored[k] *= noble_habits.FOCUS_BONUS
            elif lean < 0:
                scored[k] /= noble_habits.FOCUS_BONUS

    def noble_preaim(s, now, me, toward=None):
        """(custom, Nov 22) Noble, nobody known: where men came into view most from where it stands (noble_habits.preaim,
        each person on the other team's own angles weighted up), a line to it, walking within LOOK_CONE of its way.
        Kept PREAIM_KEEP s while it moves under 1 u. None: none learned here."""
        if not noble.tune(getattr(s, "game", None))["preaim"] or me.vehicle not in (None, -1):
            return None
        c = getattr(s, "_noble_preaim", None)
        if c is not None and now < c[0] and (me.pos - c[1]).flat() < 1.0 and (c[2] is None or s._in_cone(me, c[2], toward)):
            return c[2]
        T, e = s.T(), eye(me)
        got = noble_habits.preaim(s.noble_layout(), me.pos, e, T.los, getattr(s, "noble_people_now", ()),
                                  ok=lambda q: s._in_cone(me, q, toward))
        q = got[0] if got is not None else None
        s._noble_preaim = (now + noble_habits.PREAIM_KEEP, me.pos, q)
        return q

    def noble_opener_miss(s, now, me, target, tid, head):
        """(custom, Nov 23) Noble's opening shot at tid (NOBLE_OPENER_MISS): (height over his feet, to the side) of the
        point just past his edge it aims while this opener is a miss, else None. Decided once, on the first tick it
        fights him after NOBLE_OPENER_GAP s without a shot at him: the chance NOBLE_OPENER_MISS x the swing (the angle off
        him then, 30 degrees typical) x his strafe (his speed across the line, 2.2 u/s a run) x its own move."""
        shot_at = s.__dict__.setdefault("noble_shot_at", {})
        op = getattr(s, "noble_opener", None)
        if op is not None and (op[0] != tid or now - op[3] > NOBLE_OPENER_GAP + NOBLE_OPENER_HOLD):
            op = None                                   # (a switch to another man, or an old one never fired: anew)
        if op is None:
            if now - shot_at.get(tid, -99.0) < NOBLE_OPENER_GAP:
                return None
            yaw_to = math.atan2(target.pos.y - me.pos.y, target.pos.x - me.pos.x)
            turn = wrap(yaw_to - me.yaw)
            dx, dy = target.pos.x - me.pos.x, target.pos.y - me.pos.y
            n = math.hypot(dx, dy) or 1.0
            across = abs((target.vel.x * -dy + target.vel.y * dx) / n)
            mine = math.hypot(me.vel.x, me.vel.y) > 1.5 or abs(me.vel.z) > 0.5
            k = ((0.6 + 0.4 * min(abs(turn) / math.radians(30.0), 2.0)) * (0.8 + 0.4 * min(across / 2.2, 1.0))
                 * (1.15 if mine else 1.0))
            miss = s.rng.random() < min(0.9, NOBLE_OPENER_MISS * k)
            op = s.noble_opener = (tid, miss, 1.0 if turn > 0 else -1.0, now)
            st = s.__dict__.setdefault("noble_opener_stats", [0, 0])
            st[0] += 1
            st[1] += int(miss)
        if not op[1] or now - op[3] > NOBLE_OPENER_HOLD:
            return None
        if head:
            h = (target.head_pos.z - target.pos.z) if target.head_pos is not None else aim_height(True, crouched(target))
            return h, op[2] * NOBLE_MISS_HEAD_LAT
        return aim_height(False, crouched(target)), op[2] * NOBLE_MISS_BODY_LAT

    def noble_fired(s, now, snap, act, was_firing):
        """(custom, Nov 20) A Noble press of a precision gun at the man it fights: watched (noble_learn)."""
        me = snap.player(s.id)
        part_ = getattr(s, "shot_part", None)
        if act.fire and not was_firing and part_ is not None:
            # (custom, Nov 23) the first press at him ends his opener; a planned miss is not for the shot book
            s.__dict__.setdefault("noble_shot_at", {})[part_[0]] = now
            op = getattr(s, "noble_opener", None)
            if op is not None and op[0] == part_[0]:
                s.noble_opener = None
                if op[1] and now - op[3] <= NOBLE_OPENER_HOLD:
                    s.note("noble: the opener just wide")
                    return
        if (not act.fire or was_firing or me is None or not me.alive or me.weapon not in PRECISION or part_ is None
                or me.vehicle not in (None, -1) or not noble.tune(getattr(s, "game", None))["shot_learn"]):
            return
        target = snap.player(part_[0])
        if target is None or target.vehicle not in (None, -1):
            return          # (custom, Nov 26: a man in a vehicle: the rounds hit it, his own shield never says)
        if getattr(s, "noble_watch", None) is None:
            s.noble_watch = noble.ShotWatch(getattr(s, "game", None))
        s.noble_watch.pressed(now, snap, me, part_[0], dist(me.pos, target.pos), me.weapon, part_[1],
                              FIRE_GAP.get(me.weapon, 0.2))

    @staticmethod
    def noble_lead_s(snap):
        """(custom, Nov 21, the owner: "noble only misses when Im strafing at full speed ... just max speed to one side")
        How far on to lead a man: the snapshot's real age when this bot's action goes out (live: read at snap.read_wall,
        tools/live_bots.py; the bots think and send one after another, after the tick's other work, so the age varies
        by bot and tick, the brain's loop 34 ms median, 77 ms p90) and NOBLE_APPLY_S for botcore's next game tick. A
        fixed DEMON_LEAD_S (0.034 s) fell short on the older reads: a man at full strafe (about 2.5 u/s) moves 0.1 u,
        a head's half-width, in 0.04 s. None without a read time (the simulator, tests): DEMON_LEAD_S."""
        rw = getattr(snap, "read_wall", None)
        if rw is None:
            return None
        return min(NOBLE_LEAD_MAX, max(0.0, time.time() - rw) + NOBLE_APPLY_S)

    def noble_sprint_off(s, now, me, act, kind):
        """(custom, Nov 21, the owner's report "queen just refuses to shoot me") Reach's sprint, once on, runs on after
        the button is let go, and no shot fires while it is on: Queen of Dark pressed the trigger 7 times in 2.5 s at
        2.5 u, sprint on, the magazine full, and died (0 of 45 DMR presses with sprint on fired in that match, 40 of
        them Noble's). A second press ends it (77 of 79 live within 0.2 s). Noble in a fight with a man in view taps the
        button once, again only after NOBLE_SPRINT_RETAP while it still reads on. Not its own sprint held to close a gap."""
        held, s.noble_eq_prev = getattr(s, "noble_eq_prev", False), act.equipment
        if not (profiles.fixed_noble(s.p) and getattr(s, "game", None) == "reach" and me.equipment == "sprint"
                and me.ability_on and kind == "fight" and me.vehicle in (None, -1) and s.per.visible_enemies()):
            return
        press = getattr(s.kit, "press", None)
        if press is not None and press[0] == "sprint" and now < getattr(s.kit, "hold_until", 0.0):
            return
        if held and now - getattr(s, "noble_sprint_tap", -9.0) >= NOBLE_SPRINT_RETAP:
            # (Nov 21, the owner's 1v1: its own sprint's button still down from the run away, the tap on top of it was
            # no new press: sprint on 0.4 s more, until the retap) let go this tick, tap the next
            act.equipment = act.ability = False
            s.noble_eq_prev = False
            return
        if now - getattr(s, "noble_sprint_tap", -9.0) < NOBLE_SPRINT_RETAP:
            act.equipment = act.ability = False            # (let go between taps: each tap a new press)
            s.noble_eq_prev = False
            return
        s.noble_sprint_tap = now
        act.equipment, act.ability = True, hold_bit(s.game, "sprint")
        s.noble_eq_prev = True
        s.notes.append("sprint: tapped off, a man in view")

    def peek_timing(s, now, me, snap, scores, seen):
        """(custom, Nov 18, owner: "I know ... how long it takes for them to look away") Reach Demon and Mythic about to
        walk out on a man out of its sight (its top score a hunt or push toward where he is): when the team sees him
        (TEAM_FACING, under PEEK_FRESH s old) facing its way within PEEK_WATCH_HALF and within PEEK_R, it waits where it
        is (PEEK_WAIT_SCORE) until he looks away, PEEK_WAIT_S at most; then it goes. A weak man (weak: a low difficulty,
        slow to turn on it) is not waited for. Not in a vehicle, carrying, in Race or Infection."""
        if (s.game != "reach" or not s.team_demon() or not scores or me.vehicle not in (None, -1) or me.has_flag
                or snap.mode in ("race", "infection") or noble.skips(s.p, "peek", getattr(s, "game", None))):   # (Nov 20: Noble's tune)
            s.peek_wait = None
            return
        top = max(scores, key=scores.get)
        if top[0] != "hunt" or not isinstance(top[1], Vec):
            s.peek_wait = None
            return
        near = [(dist(b.pos, top[1]), k) for k, b in s.per.beliefs.items() if isinstance(k, int) and k not in seen
                and now - b.t < 3.0]
        if not near or min(near)[0] > THIRD_ANGLE_R + 2.0:
            s.peek_wait = None
            return
        k = min(near)[1]
        e = snap.player(k)
        team = ((s.map or {}).get("name"), me.team)
        if profiles.fixed_noble(s.p) and any(j != me.id and kk == k and 0.0 <= now - t <= TEAM_FRESH
                                             for j, (t, kk) in TEAM_TARGETS.get(team, {}).items()):
            # (Nov 21, the owner's report "Cedercare and Morshix didnt shoot at me": Morbix's third party on him was
            # cancelled by this wait, his face turned its way while he fought Cedercare at 3 u) a man a teammate fights
            # now is not waited for: he is busy, the angle is the point
            if getattr(s, "peek_wait", None) is not None:
                s.note(f"peek: #{k} is fighting a teammate, go")
            s.peek_wait = None
            return
        f = TEAM_FACING.get(team, {}).get(k)
        if e is None or not e.alive or s.weak(e) or f is None or not 0.0 <= now - f[0] <= PEEK_FRESH \
                or dist(me.pos, f[2]) > PEEK_R:
            s.peek_wait = None
            return
        off = abs(wrap(math.atan2(me.pos.y - f[2].y, me.pos.x - f[2].x) - f[1]))
        if off > PEEK_WATCH_HALF:
            if getattr(s, "peek_wait", None) is not None:
                s.note(f"peek: #{k} looked away, go")
            s.peek_wait = None
            return
        w = getattr(s, "peek_wait", None)
        if w is None or w[0] != k:
            w = s.peek_wait = (k, now)
        if now - w[1] >= PEEK_WAIT_S:
            return                                  # (waited long enough: he holds the angle, the usual rules)
        for key in [x for x in scores if x[0] == "hunt" and isinstance(x[1], Vec)
                    and dist(x[1], e.pos) <= THIRD_ANGLE_R + 2.0]:
            del scores[key]
        scores[("retreat", me.pos)] = max(scores.get(("retreat", me.pos), 0.0), PEEK_WAIT_SCORE)
        spots = [(t, p) for t, p in getattr(s, "peek_spots", ()) if now - t < 3.0]
        s.peek_spots = spots[-8:] + [(now, me.pos)]       # (peek_shuffle: a retreat goal that is this wait's own spot)
        s.note(f"peek: #{k} is looking this way, wait for him to look away")

    def hold_shuffle(s, now, me, act, hidden_from=None):
        """(custom, Nov 22, the owner on his friend's "bots stop moving and players never stop moving": "holding a door
        wait they can strafe a little, and same as 3. Just make them strafe or move, or crouch walk. Anything other than
        standing completely still in the open") A hold on the spot (a pre-nade's doorway, a peek waited out) as a person
        holds one: side steps of SHUFFLE_STEP s across the view, now and then crouched (a crouch walk), kept within
        SHUFFLE_LEASH u of where the hold began (back toward it past that). hidden_from (a point: the man waited on): a
        step that would show us to him is not taken; with no hidden step either way, a crouch on the spot. Live, before:
        Demon and Noble stood still 10-13% of their time alive, these two holds a third of it (recharging in cover,
        the rest, is left as it is)."""
        sh = getattr(s, "_shuffle", None)
        if sh is None or now - sh["t"] > 0.5 or (me.pos - sh["anchor"]).flat() > SHUFFLE_LEASH + 1.0:
            sh = s._shuffle = dict(anchor=me.pos, dir=s.rng.choice((-1, 1)), until=0.0, crouch=False, t=now)
        sh["t"] = now
        if now >= sh["until"]:
            sh["dir"] = -sh["dir"] if s.rng.random() < 0.8 else sh["dir"]
            sh["until"] = now + s.rng.uniform(*SHUFFLE_STEP)
            sh["crouch"] = s.rng.random() < SHUFFLE_CROUCH
            sh["mag"] = s.rng.uniform(*SHUFFLE_MAG)
        side_yaw = act.yaw + math.pi / 2                  # (a positive strafe: this way)
        right = Vec(math.cos(side_yaw), math.sin(side_yaw), 0.0)
        fwd = Vec(math.cos(act.yaw), math.sin(act.yaw), 0.0)
        off = me.pos - sh["anchor"]
        side = off.x * right.x + off.y * right.y
        ahead = off.x * fwd.x + off.y * fwd.y
        if abs(side) > SHUFFLE_LEASH:
            sh["dir"] = -1 if side > 0 else 1             # (back toward the spot)
        d = sh["dir"]
        if hidden_from is not None:
            T = s.T()
            seen_at = lambda dd: T.los(hidden_from, eye(me) + right * (dd * SHUFFLE_PROBE))
            try:
                if seen_at(d):
                    d = -d if not seen_at(-d) else 0
            except Exception:
                d = 0
            sh["dir"] = d or sh["dir"]
        act.strafe = d * sh["mag"]
        act.forward = -0.4 if ahead > SHUFFLE_LEASH else (0.4 if ahead < -SHUFFLE_LEASH else 0.0)
        act.sprint = False
        if sh["crouch"] or d == 0:
            act.crouch = True

    def peek_shuffle(s, now, me, act, kind, arg):
        """(custom, Nov 22) Waiting for a man to look away (peek_timing's hold on its own spot): hold_shuffle, kept out
        of his sight. Only on a retreat goal that is one of the wait's own spots (peek_spots), not a recharge's cover."""
        w = getattr(s, "peek_wait", None)
        if (w is None or kind != "retreat" or not isinstance(arg, Vec) or (me.pos - arg).flat() > 1.5
                or me.vehicle not in (None, -1) or now - w[1] >= PEEK_WAIT_S
                or not any(dist(p, arg) < 0.05 for _, p in getattr(s, "peek_spots", ()))):
            return
        b = s.per.beliefs.get(w[0])
        s.hold_shuffle(now, me, act, hidden_from=(b.pos + Vec(0.0, 0.0, EYE)) if b is not None else None)

    # --- (custom, Nov 22) Take Space: see TEAM_SPACE above ---
    def take_space_on(s):
        """Take Space for this bot: Demon or Noble as TAKE_SPACE_TIERS names them (Noble: its tune's take_space too), and
        every Flanker and Rusher but Easy's (space_always)."""
        if s.space_always():
            return True
        if not profiles.fixed_demon(s.p):
            return False
        if profiles.fixed_noble(s.p):
            return "noble" in TAKE_SPACE_TIERS and bool(noble.tune(getattr(s, "game", None))["take_space"])
        return "demon" in TAKE_SPACE_TIERS

    def space_always(s):
        """(custom, Nov 24, the owner) A Flanker or Rusher, not Easy: Take Space all match (SPACE_ALWAYS). A Noble's as
        its tune's take_space says."""
        if s.p.personality not in SPACE_ALWAYS or s.p.tier == "novice":
            return False
        if profiles.fixed_noble(s.p):
            return bool(noble.tune(getattr(s, "game", None))["take_space"])
        return True

    def space_anchor(s, snap):
        """The team's Slayer anchor on its post (director.slayer_slots): it keeps its post, it takes no space."""
        p = s.order.point
        if s.order.role == "mid" and p is not None and profiles.kd_warrior(s.p):
            return True             # (custom, Nov 29) a KD Warrior keeps its hot spot (director.kd_orders)
        return (snap.mode == "slayer" and s.order.role == "mid" and p is not None
                and any(dist(p, q) < 1.0 for q in (s.map or {}).get("positions") or ()))

    def space_target(s, me, snap):
        """(where it takes space toward, the words for it): the objective (the hill, the ball, their flag, Invasion's
        zone or core, else its order's point); Slayer: a power weapon lying within 40 u, else where an enemy was last
        known, else the team's hot zone. (None, None): nowhere."""
        mode = getattr(snap, "mode", "slayer")
        if mode == "king" and getattr(snap, "hill", None) is not None:
            return snap.hill, "the hill"
        if mode == "oddball" and getattr(snap, "ball", None) is not None:
            return snap.ball, "the ball"
        if mode == "ctf":
            f = next((f for t, f in (snap.flags or {}).items() if t != me.team), None)
            if f is not None:
                return f.pos, "their flag"
        inv = list(getattr(snap, "inv_zones", None) or []) + ([snap.inv_core] if getattr(snap, "inv_core", None) else [])
        if inv:
            return min(inv, key=lambda q: dist(q, me.pos)), "the objective"
        if mode != "slayer":
            return (s.order.point, "the objective") if s.order.point is not None else (None, None)
        guns = [(dist(me.pos, q), q, n) for n, q in (getattr(snap, "ground_weapons", None) or ())
                if s.rank(n) >= POWER_GRAB_RANK and dist(me.pos, q) < 40.0]
        if guns:
            _, q, n = min(guns, key=lambda g: g[0])
            return q, f"the {n}"
        known = [b for k, b in s.per.beliefs.items() if isinstance(k, int)]
        if known:
            return max(known, key=lambda b: b.t).pos, "where they were"
        hs = getattr(s, "hot_spot", None)
        return (hs, "the hot zone") if hs is not None else (None, None)

    def space_pair(s, q, frm):
        """A spot SPACE_PAIR_R u from hot spot q on its floor, on frm's side: beside the teammate holding it."""
        try:
            T = s.T()
        except Exception:
            return q
        base = math.atan2(frm.y - q.y, frm.x - q.x)
        for da in (0.6, -0.6, 1.2, -1.2, 0.0):
            a = base + da
            p = Vec(q.x + math.cos(a) * SPACE_PAIR_R, q.y + math.sin(a) * SPACE_PAIR_R, q.z)
            try:
                z = T.nav_z(p.x, p.y, p.z)
                if z is not None and abs(z - q.z) < 0.6 and T.ground_ok(p.x, p.y, z, drop=0.6):
                    return Vec(p.x, p.y, z)
            except Exception:
                return q
        return q

    def noble_rotation(s, snap):
        """(custom, Nov 27) A Noble in Slayer on a map with the owner's spots (its tune's owner_spots): [(spot, value,
        visit s)], else None. A map variant's spots are its base map's, pooled over its layouts: kept where this layout
        has floor within a unit of it."""
        if (not profiles.fixed_noble(s.p) or getattr(snap, "mode", "slayer") != "slayer"
                or not noble.tune(getattr(s, "game", None)).get("owner_spots")):
            return None
        name = (s.map or {}).get("name")
        if not name:
            return None
        if name not in _OWNER_SPOTS:
            _OWNER_SPOTS[name] = s.owner_spots_load(name)
        return _OWNER_SPOTS[name] or None

    def owner_spots_load(s, name):
        """The owner's spots on this map (owner_profile.json): those of NOBLE_ROT_MIN_KILLS kills or more."""
        import json
        import os
        from .maps import ROOT as MAPS
        base = name.replace(chr(92), "/").partition("/variants/")[0]
        try:
            with open(os.path.join(MAPS, base, "owner_profile.json"), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return []
        T = None
        if base != name:
            try:
                T = s.T()
            except Exception:
                return []
        out = []
        for sp in d.get("spots") or ():
            if sp.get("kills", 0) < NOBLE_ROT_MIN_KILLS or len(sp.get("pos") or ()) < 3:
                continue
            q = Vec(*sp["pos"][:3])
            if T is not None:
                try:
                    if not T.walkable(q) or abs(T.nav_z(q.x, q.y, q.z) - q.z) > 1.0:
                        continue
                except Exception:
                    continue
            kd = (sp["kills"] + 1.0) / (sp.get("deaths", 0) + 1.0)
            visit = min(NOBLE_ROT_VISIT[1], max(NOBLE_ROT_VISIT[0], sp.get("median_visit_s", 4.0)))
            out.append((q, sp.get("kills_per_min", 0.0) * min(3.0, kd), visit))
        return out

    def noble_rot_known(s, now, me, snap):
        """(custom, Nov 27) Where living enemies were known within NOBLE_ROT_KNOWN_S s (eyes, radar, callouts, hits)."""
        out = []
        for k, b in s.per.beliefs.items():
            e = snap.player(k) if isinstance(k, int) else None
            if e is not None and e.alive and e.team != me.team and now - b.t < NOBLE_ROT_KNOWN_S:
                out.append(b.pos)
        return out

    def noble_rot_safe(s, now, me, snap, claims, sp, rot):
        """(custom, Nov 27, the owner: "Rotate only when it's safe: no enemy known near the path, or just after a kill")
        Its visit over: on to the next spot only just after a kill (a visit and NOBLE_ROT_KILL_S s: a kill there held
        it a visit more) or with no enemy known within
        NOBLE_ROT_SAFE_R of the way there; else it stays on this one."""
        ks = getattr(s, "kill_seen", None)
        if ks is not None and now - ks[0] <= sp.get("visit", 0.0) + NOBLE_ROT_KILL_S:
            return True                         # (a kill lately: a kill there held it a visit more, then on at once)
        nxt = s.noble_rot_pick(now, me, snap, claims, sp["held"] + [sp["spot"]], rot)
        if nxt is None:
            return True
        ax, ay, bx, by = me.pos.x, me.pos.y, nxt[0].x, nxt[0].y
        L2 = (bx - ax) ** 2 + (by - ay) ** 2
        for p in s.noble_rot_known(now, me, snap):
            u = 0.0 if L2 < 1e-6 else max(0.0, min(1.0, ((p.x - ax) * (bx - ax) + (p.y - ay) * (by - ay)) / L2))
            if math.hypot(p.x - (ax + (bx - ax) * u), p.y - (ay + (by - ay) * u)) < NOBLE_ROT_SAFE_R:
                return False
        return True

    def noble_rot_pick(s, now, me, snap, claims, held, rot):
        """(spot, words, visit s) the owner's best spot now: his value there, halved NOBLE_ROT_DIST_K u off, within
        NOBLE_ROT_REACH, not one held this round (else not the one just left), not one a teammate claimed or stands on.
        None: none open."""
        live = [q for j, (t, q) in claims.items() if j != me.id and now - t < 3.0]
        mates = [p.pos for p in snap.players if p.team == me.team and p.id != me.id and p.alive]
        bans = getattr(s, "goal_ban", {})
        known = s.noble_rot_known(now, me, snap)          # (custom, Nov 27: a spot that sees him, NOBLE_ROT_SEE_K)
        try:
            T = s.T() if known else None
        except Exception:
            T = None
        up = Vec(0.0, 0.0, 0.62)
        for skip in (held, held[-1:]):
            best = None
            for q, v, visit in rot:
                d = dist(me.pos, q)
                if (d > NOBLE_ROT_REACH or any(dist(q, h) < 1.0 for h in skip)
                        or bans.get(s._goal_key(("hold", q)), 0.0) > now
                        or any(dist(q, c) < SPACE_TAKEN_R for c in live + mates)):
                    continue
                score = v / (1.0 + d / NOBLE_ROT_DIST_K)
                if T is not None:
                    try:
                        if any(dist(q, e) < 40.0 and T.los(q + up, e + up) for e in known):
                            score *= NOBLE_ROT_SEE_K
                    except Exception:
                        pass
                if best is None or score > best[0]:
                    best = (score, q, visit, v)
            if best is not None:
                return best[1], f"the owner's spot ({best[3]:.1f} kills a minute there)", best[2]
        return None

    def space_pick(s, now, me, snap, claims, held):
        """(spot, words) the next hot spot: within SPACE_REACH, SPACE_FORWARD nearer the target than we are, not one
        held already this time, nearest us (and a little the target). One a teammate claimed or stands on is passed;
        with no free one, beside the teammate on the best one (two at most a spot). None: no spot forward."""
        target, why = s.space_target(me, snap)
        if target is None:
            return None
        live = {j: q for j, (t, q) in claims.items() if j != me.id and now - t < 3.0}
        mates = [p for p in snap.players if p.team == me.team and p.id != me.id and p.alive]
        d_me = dist(me.pos, target)
        bans = getattr(s, "goal_ban", {})
        free, taken = [], []
        # (custom, Nov 24) the owner's spots, the team's stale ones, high ground, a Flanker's crossfire: OWN_SPOT_HIGH ..
        info = {(round(i["pos"].x, 1), round(i["pos"].y, 1), round(i["pos"].z, 1)): i
                for i in (s.map or {}).get("position_info") or ()}
        high = profiles.fixed_high(s.p)
        flank = s.p.personality == "flanker"
        cover = getattr(s, "cover_seen", None) or {}
        from .director import COVER_STALE_S
        try:
            T = s.T() if flank else None
        except Exception:
            T = None
        eye = Vec(0.0, 0.0, 0.62)
        mate_way = [math.atan2(p.pos.y - target.y, p.pos.x - target.x) for p in mates]
        for q in (s.map or {}).get("positions") or ():
            if dist(q, me.pos) > SPACE_REACH:
                continue
            side = False
            if dist(q, target) > d_me - SPACE_FORWARD:
                # (a Flanker: a spot to the side that sees the target too, not much farther from it)
                if not (flank and T is not None and dist(q, target) <= d_me + CROSS_BACK):
                    continue
                try:
                    if not T.los(q + eye, target + eye):
                        continue
                except Exception:
                    continue
                side = True
            if any(dist(q, h) < 1.0 for h in held) or bans.get(s._goal_key(("hold", q)), 0.0) > now:
                continue
            who = {j for j, c in live.items() if dist(c, q) < SPACE_TAKEN_R + SPACE_PAIR_R}
            who |= {p.id for p in mates if dist(p.pos, q) < SPACE_TAKEN_R}
            # (the next one forward: a step, not a run to the far end)
            v = dist(me.pos, q) + (CROSS_TARGET_K if flank else 0.3) * dist(q, target)
            k = (round(q.x, 1), round(q.y, 1), round(q.z, 1))
            i = info.get(k) or {}
            if i.get("owner"):
                v -= OWN_SPOT_HIGH if high else OWN_SPOT_BONUS   # (the owner's own hot spot first)
            if k in cover:
                v -= SPACE_STALE * min(1.0, max(0.0, now - cover[k]) / COVER_STALE_S)   # (nobody of ours there lately)
            if high:
                v -= HIGH_SPOT * min(1.0, max(0.0, float(i.get("height", 0.0) or 0.0)) / HIGH_SPOT_U)
            if flank and mate_way:
                a = math.atan2(q.y - target.y, q.x - target.x)
                sep = min(abs(wrap(a - m)) for m in mate_way)
                v -= CROSS_BONUS * min(1.0, math.degrees(sep) / CROSS_FULL)   # (round the fight from the team)
            if not who:
                free.append((v, q, side))
            elif len(who) < 2:
                taken.append((v, q, min(who)))
        if free:
            _, q, side = min(free, key=lambda x: x[0])
            return q, (f"a hot spot to the side of {why}" if side else f"the next hot spot toward {why}")
        if taken:
            _, q, j = min(taken, key=lambda x: x[0])
            return s.space_pair(q, me.pos), f"#{j} has the spot toward {why}: moving up with him"
        return None

    def space_end(s, claims, me):
        s.space = None
        claims.pop(me.id, None)

    def take_space(s, now, me, snap, scores, seen):
        """(custom, Nov 22, the owner's "Take Space") Demon and Noble: after a kill (kill_check: the man it fought went
        down) or a fight ended with nobody known within SPACE_CLEAR_R for SPACE_CLEAR_S s, the next hot spot forward
        (space_pick) as a hold goal (SPACE_SCORE), then the next after SPACE_KILLS more kills or SPACE_QUIET s quiet there.
        Not hurt (a recharge first), carrying, in a vehicle, as the objective's runner, an escort, a defender or crew, as the
        team's Slayer anchor, in Race, Infection or Firefight, or on a map with no hot spots. Fights and hunts win.
        (custom, Nov 24) A Flanker or Rusher but Easy (space_always): all match, started without a kill, never ended by
        SPACE_ACTIVE or SPACE_STEPS; nothing forward: again after SPACE_RETRY s."""
        key = ((s.map or {}).get("name"), me.team)
        claims = TEAM_SPACE.setdefault(key, {})
        if (not s.take_space_on() or me.has_flag or me.vehicle not in (None, -1) or not me.alive
                or getattr(snap, "mode", "slayer") in ("race", "infection", "firefight")
                or s.order.role in ("runner", "escort", "defender", "drive", "ride", "board") or s.space_anchor(snap)
                or not (s.map or {}).get("positions")):
            s.space_end(claims, me)
            return
        ks = getattr(s, "kill_seen", None)
        new_kill = ks is not None and ks[0] > getattr(s, "space_kill_t", -9.0)
        if new_kill:
            s.space_kill_t = ks[0]
        if s.goal[0] == "fight":
            s.space_fight_t = now
        fought = now - getattr(s, "space_fight_t", -99.0)
        near = any(isinstance(k, int) and now - b.t < SPACE_CLEAR_S and dist(b.pos, me.pos) < SPACE_CLEAR_R
                   for k, b in s.per.beliefs.items())
        cleared = SPACE_CLEAR_S <= fought < 6.0 and not near and not seen
        hurt = now < getattr(s, "recharge_until", 0.0) or (not snap.shieldless and me.shield < 0.9)
        rot = s.noble_rotation(snap)                     # (custom, Nov 27: Noble on the owner's spots)
        always = s.space_always() or bool(rot)           # (custom, Nov 24: a Flanker or Rusher, all match)
        sp = getattr(s, "space", None)
        if sp is None:
            if not (new_kill or cleared or (always and now >= getattr(s, "space_retry", 0.0))) or hurt:
                claims.pop(me.id, None)
                return
            sp = s.space = dict(steps=0, until=now + SPACE_ACTIVE, spot=None, at=None, kills=0, held=[], why="")
            s.space_fight_t = -99.0                       # (one start a fight)
        elif new_kill:
            sp["until"] = now + SPACE_ACTIVE
            if sp["at"] is not None:
                sp["kills"] += 1
                if sp.get("owner"):                       # (custom, Nov 27: a kill there, a whole visit more)
                    sp["visit_end"] = max(sp.get("visit_end", now), now + sp.get("visit", SPACE_QUIET))
        if hurt:
            sp["until"] = max(sp["until"], now + 8.0)     # (a recharge first: the space is taken after it)
            if sp["at"] is not None:
                sp["at"] = now                            # (its quiet time there starts again)
                sp["visit_end"] = now + sp.get("visit", SPACE_QUIET)
        if now > sp["until"]:
            if not always:
                s.space_end(claims, me)
                return
            sp["until"] = now + SPACE_ACTIVE              # (all match: never runs out)
        if sp["spot"] is not None:
            at_r = NOBLE_ROT_AT_R if sp.get("owner") else SPACE_AT_R
            if sp["at"] is None and (me.pos - sp["spot"]).flat() < at_r and abs(me.pos.z - sp["spot"].z) < 1.5:
                sp["at"] = now
                sp["visit_end"] = now + sp.get("visit", SPACE_QUIET)
            if sp.get("owner"):                           # (his spot: his own visit there, then the next, if safe)
                ready = (sp["at"] is not None and not seen
                         and now >= sp.get("visit_end", sp["at"] + sp.get("visit", SPACE_QUIET)))
                done = ready and s.noble_rot_safe(now, me, snap, claims, sp, rot)
                if ready and not done:
                    s.note("noble: staying on the spot, a man near the way on")
            else:
                done = sp["at"] is not None and (sp["kills"] >= SPACE_KILLS or (now - sp["at"] > SPACE_QUIET and not seen))
            banned = getattr(s, "goal_ban", {}).get(s._goal_key(("hold", sp["spot"])), 0.0) > now
            if done or banned:
                sp["held"].append(sp["spot"])
                sp["spot"] = None
                sp["steps"] += 1
                if sp["steps"] >= SPACE_STEPS:
                    if not always:
                        s.space_end(claims, me)
                        return
                    sp["steps"], sp["held"] = 0, sp["held"][-1:]   # (all match: on, every spot again but the last)
        if sp["spot"] is None:
            got = s.noble_rot_pick(now, me, snap, claims, sp["held"], rot) if rot else \
                s.space_pick(now, me, snap, claims, sp["held"])
            if got is None:
                s.space_end(claims, me)
                if always:
                    s.space_retry = now + SPACE_RETRY     # (no spot forward now: again in a moment)
                return
            sp["spot"], sp["at"], sp["kills"], sp["why"] = got[0], None, 0, got[1]
            sp["owner"], sp["visit"] = len(got) > 2, (got[2] if len(got) > 2 else SPACE_QUIET)
            s.note(f"take space: {got[1]}")
        claims[me.id] = (now, sp["spot"])
        k = ("hold", sp["spot"])
        if seen and not hurt and sp["at"] is None and profiles.demon_rules(s.p):
            # (custom, Nov 27, the owner: "Take Space / hot spot add this to the shoots while still walking to it")
            # Demon, Mythic and Noble on their way to the spot with a man in view: on to it, fighting him on the way
            # (on_way_target), while it is a fight it wins (POWER_PUSH_ODDS, all of them in view on it at once), as a
            # power weapon run does (power_commit). Losing: the usual choice (break off, cover, a fight)
            men = [j for j in seen if j in s.per.beliefs and dist(me.pos, s.per.beliefs[j].pos) <= DEMON_ENGAGE_R]
            th = [t for j in men for _, t in s.odds_threats(now, me, snap, [], only=j, all_aware=True)]
            if men and (odds_model.simulate(th) if th else 9.0) >= POWER_PUSH_ODDS:
                rest = [v for key, v in scores.items() if key != k]
                scores[k] = max(scores.get(k, 0.0), SPACE_SCORE, (max(rest) if rest else 0.0) + POWER_COMMIT_MARGIN)
                s.note(f"take space: on to it, fighting {len(men)}")
            return
        if seen or hurt:
            return                                        # (a man in view, or its shield first: their goals win)
        scores[k] = max(scores.get(k, 0.0), SPACE_SCORE)

    def space_shuffle(s, now, me, act, kind, arg):
        """(custom, Nov 22) On its Take Space spot (the hold's loiter about it), standing between its loiter's steps:
        hold_shuffle, never standing still there."""
        sp = getattr(s, "space", None)
        if (sp is None or sp["spot"] is None or kind != "hold" or not isinstance(arg, Vec) or dist(arg, sp["spot"]) > 0.05
                or (me.pos - arg).flat() > SPACE_AT_R or me.vehicle not in (None, -1)
                or abs(act.forward) + abs(act.strafe) >= 0.2):
            return
        s.hold_shuffle(now, me, act)

    @optional_search(None)
    def break_point(s, me, others, cur_pos):
        """The nearest walkable spot within DEMON_BREAK_RINGS, a short walk off, none of `others` has a line to: in each
        ring one the man it fights (cur_pos) still sees first, else one nobody sees. None: no such spot."""
        T = s.T()
        for r in DEMON_BREAK_RINGS:
            hidden = None
            for i in range(16):
                a = i * math.pi / 8
                p = Vec(me.pos.x + math.cos(a) * r, me.pos.y + math.sin(a) * r, me.pos.z)
                try:
                    if not T.walkable(p) or any(T.los(q, p) for q in others):
                        continue
                    steps = T.path_ahead(me.pos, p, n=int((r * 2.0 + 4.0) / 0.25), limit=r * 2.0 + 4.0)
                    if not steps or dist(steps[-1], p) >= 1.0 or abs(steps[-1].z - me.pos.z) >= 1.5:
                        continue
                    q = steps[-1]
                    if any(T.los(o, q) for o in others):
                        continue
                    if cur_pos is not None and T.los(cur_pos, q):
                        return q                # the 2-on-1 made a 1v1
                except Exception:
                    continue
                hidden = hidden or q
            if hidden is not None:
                return hidden
        return None

    @optional_search(None)
    def hidden_spot(s, me, threats):
        """The nearest walkable place a short walk off that no threat has a line to (maps without LiDAR cover spots:
        cover_from finds none there). Rings out to 10 u."""
        T = s.T()
        for r in (1.5, 3.0, 4.5, 6.0, 8.0, 10.0):
            for i in range(12):
                a = i * math.pi / 6
                p = Vec(me.pos.x + math.cos(a) * r, me.pos.y + math.sin(a) * r, me.pos.z)
                try:
                    if not T.walkable(p) or any(T.los(t, p) for t in threats):
                        continue
                    steps = T.path_ahead(me.pos, p, n=int((r * 2.0 + 4.0) / 0.25), limit=r * 2.0 + 4.0)
                except Exception:
                    continue
                if steps and dist(steps[-1], p) < 1.0 and abs(steps[-1].z - me.pos.z) < 1.5:
                    q = steps[-1]                 # (where the walk ends, up to 1 u off: hidden there too)
                    if not any(T.los(t, q) for t in threats):
                        return q
        return None

    def out_of_reach(s, me, p, d):
        """p is over us (CORNER_CLIMB) and no walkable way leads up to it within a short walk: a man on a ledge we
        cannot run onto (live Forge World, Nov 7: a push strafed into a platform's wall 3 s, its man 1.9 u up)."""
        if p.z - me.pos.z < CORNER_CLIMB:
            return False
        try:
            steps = s.T().path_ahead(me.pos, p, n=int((d * 2.0 + 8.0) / 0.25), limit=d * 2.0 + 8.0)
        except Exception:
            return False
        return not steps or dist(steps[-1], p) > 1.5

    def on_death(s, killer_id):
        s.last_killer = killer_id
        # a new life picks its route again (the director's pick_route, which steers off where the team keeps dying):
        # kept, a runner took the lane it first drew every life of the match (the director keeps a live runner's route),
        # one lane all game on the three-lane maps (Lockout, Island, Guardian)
        s.order = Order(s.order.role, s.order.point, s.order.target)
        s.via_left, s.prong_passed = [], False      # (a blitz's prong again from the respawn: director.prong_via)
        s.per = Perception(s.p, s.rng)
        s.aim = Aim(s.p, s.rng)
        s.engaged_since = None

    # --- per tick
    def think(s, now, dt, snap, los, nav, callouts, items=None):
        fields, s.skip_optional = tier_budget(s.p, pass_late())   # (custom, Nov 23: its tier's budget, tier_budget)
        st = termod_opt_state()               # (custom, Nov 22: this think's fresh route fields for tactics, optional_search;
        st["left"], st["depth"] = fields, 0   # Nov 23: this thread's, terrain.opt_state)
        me0 = snap.player(s.id)
        haz = s.kit.hazards(me0, snap) if me0 is not None and getattr(snap, "deployed", None) else ()
        haz = tuple(haz) + s.reroute_hazards(now)    # (custom, Nov 23: a runner's stalled spots gone round, reroute)
        if haz:
            nav = (lambda nav0: lambda a, b, **kw: nav0(a, b, hazards=haz, **kw))(nav)
        lanes = s.danger_lanes(me0)
        if lanes:       # (custom, Nov 19) Legendary and up: round the lanes the most people died in, when about as short
            nav = (lambda nav0: lambda a, b, **kw: nav0(a, b, avoid=lanes, **kw))(nav)
        s.kill_check(now, snap)
        s.air_crewed_note(now, snap)          # (custom, Nov 25: who was in which vehicle lately, dud_check)
        noble_on = profiles.fixed_noble(s.p)
        if noble_on:
            s.noble_learn(now, snap)          # (custom, Nov 20: Noble's shots resolved, brain/noble.py)
            s.aim.noble_lead = s.noble_lead_s(snap)   # (custom, Nov 21: led by the snapshot's real age)
        me = snap.player(s.id)
        if me and me.alive:
            # Observe full magazines during fights too, before reload_check needs the
            # reference. First seeing 3 rounds after a kill must not make 3 look full.
            top = s.__dict__.setdefault("mag_max", {})
            for w, mag in zip(me.weapons, me.mag):
                if mag >= 0:
                    top[w] = max(top.get(w, 0), mag)
        previous_shot = getattr(s, "last_shot_t", -9.0)
        act = s.plan(now, dt, snap, los, nav, callouts, items)
        if noble_on:
            s.noble_fired(now, snap, act, getattr(s, "noble_fire_was", False))   # (custom, Nov 20: a press watched)
            s.noble_fire_was = bool(act.fire)
            s.noble_habits_tick(now, snap)    # (custom, Nov 22: escapes, dodges, fights, brain/noble_habits.py)
        s.sniper_missed_last = False
        me = snap.player(s.id)
        if not s.grenades_allowed():
            act.grenade = False   # final safeguard for every grenade path, including boarding
        if me and me.alive:
            s.nade_steer(now, me, snap, act)      # (custom, Nov 18: a solved throw's view, before the turn cap)
            s.turn_cap(me, act, dt)
            shot_part = getattr(s, "shot_part", None)
            lock = getattr(s, "h4_lock", None)
            locked = None
            throwing = getattr(s, "nade_job", None) is not None   # (no shot lock over a throw's view)
            if lock is not None and me.vehicle == -1 and not act.grenade and not throwing:
                # Halo 4 Demon: the view on the chosen part every tick the line holds, past the turn cap, led
                target = snap.player(lock[0])
                if target is not None and target.alive and h4_demon_fire(s.p, s.game, me, target):
                    locked = h4_ray(me, target, lock[1], lead=True)
            if locked is None and not throwing and (act.fire and me.vehicle == -1
                    and (me.weapon in ("dmr", "sniper") or demon_precision_snap(s.p, s.game, me))   # (H2/H2A/H3 Demon)
                    and ((profiles.protected_aim(s.p)) or percentage_sniper(s.p, me))   # (Blind: no head snap)
                    and shot_part is not None):
                target = snap.player(shot_part[0])
                if (target is not None and target.alive
                        and (shot_part[1] or reach_demon_direct_fire(s.p, s.game, me, target))):
                    locked = head_solution(me, target) if shot_part[1] else chest_solution(me, target)
                    npt = getattr(s, "noble_point", None)
                    if npt is not None and npt[0] == shot_part[0] and npt[1] == now:
                        locked = (eye(me), body_point(me, target, npt[2], npt[3]))   # (custom, Nov 22: Noble's part)
                    if reach_demon_direct_fire(s.p, s.game, me, target):
                        locked = lead_ray(me, target, locked, getattr(s.aim, "noble_lead", None))   # Reach Demon: one tick of lead (lead_ray); Noble: its measured one
            if locked is not None:
                yaw, pitch = angles_to(*locked)
                # Keep the intended movement direction while snapping the shot.
                turn = wrap(act.yaw - yaw)
                c, sn = math.cos(turn), math.sin(turn)
                f, st = act.forward, act.strafe
                act.forward = max(-1.0, min(1.0, f * c - st * sn))
                act.strafe = max(-1.0, min(1.0, f * sn + st * c))
                act.yaw, act.pitch = yaw, pitch
            banshee_miss.apply(s, now, me, snap, act)   # (custom, Nov 26: a DMR press at a Banshee pilot may go wide)
            s.nade_release(now, me, act)           # (custom, Nov 18: the solved throw's press, on the capped view)
            if act.grenade and me.vehicle == -1 and me.weapon not in CHARGE and me.weapon not in LUNGE:
                s.nade_retry = dict(until=now + POST_GRENADE_RETRY, weapon=me.weapon,
                                    mag=s.current_mag(me), pressed=False, attempted=False)
                # The shot requested earlier in plan may be rejected by the throw animation.
                # Don't spend its entire firing interval before trying the weapon again.
                act.fire = s.shot_now = s.fired_last = False
                s.last_shot_t, s.next_fire = previous_shot, now
        else:
            s.nade_retry = None
        if act.melee and me is not None and me.alive and me.vehicle in (None, -1):
            # (custom, Nov 10) judged on the view the swing really goes out on, after the turn cap and the lock: before
            # them a man the capped view had not reached yet passed the check, and the press went into the air
            s.melee_check(me, snap, act)
        s.percentage_sniper_shot(now, me, snap, act)
        s.h4_pressed = bool(act.fire)   # (Halo 4 Demon's tap: a release between presses, fight)
        return act

    def grenades_allowed(s):
        return LEGENDARY_GRENADES or not profiles.fixed_high(s.p)

    @staticmethod
    def current_mag(me):
        if me.weapon not in me.weapons:
            return -1
        i = me.weapons.index(me.weapon)
        return me.mag[i] if i < len(me.mag) else -1

    def drop_ready_wait(s, now, me, act):
        """(custom, Nov 24, the owner: "I previewed how fast you can shoot after you drop the bomb. I did it 3 different
        times. Record it and apply it to the bots") After a drop to fight (flag_fight_phase), the gun's first round:
        until DROP_READY_S after the drop the trigger stays up (a press then is lost, and its fire gap charged: the bots'
        first round came 0.67-2.69 s after their drops, about 1.05 s typically, live Condemned Neutral Bomb
        20261124-185819) and the aim stays on the man; at it, the press on that very tick, then the press-and-release
        retry (retry_after_grenade) until the magazine shows the round gone. True while it waits."""
        ready = getattr(s, "drop_ready", None)
        if ready is None:
            return False
        if not me.alive or me.has_flag or me.vehicle not in (None, -1) or me.weapon in CHARGE or me.weapon in LUNGE:
            s.drop_ready = None
            return False
        if now < ready:
            act.fire = s.shot_now = False
            s.next_fire = ready
            s.note(f"bomb dropped: first round in {ready - now:.2f} s")
            return True
        s.drop_ready = None
        s.nade_retry = dict(until=now + DROP_RETRY_S, weapon=me.weapon, mag=s.current_mag(me), pressed=False,
                            attempted=False)
        return False

    def retry_after_grenade(s, now, me, on, act, distance):
        """True while this function handles an ordinary weapon after a grenade request.
        Known magazines acknowledge a shot; unknown magazines use bounded retries.
        Semiautomatics release between requests so an animation-rejected press isn't lost."""
        state = getattr(s, "nade_retry", None)
        if state is None:
            return False
        if now >= state["until"]:
            s.nade_retry = None
            if me.weapon == state["weapon"] and me.weapon not in AUTO and state["pressed"]:
                act.fire = s.shot_now = False   # finish with a release, not a lost held press
                s.next_fire = now
                return True
            return False
        if (not me.alive or me.vehicle != -1 or me.weapon != state["weapon"]
                or me.weapon in CHARGE or me.weapon in LUNGE):
            s.nade_retry = None
            return False
        mag = s.current_mag(me)
        confirmed = state["attempted"] and 0 <= mag < state["mag"]
        state["mag"] = mag
        if confirmed:
            s.nade_retry = None
            s.next_fire = now + s.fire_gap(me.weapon, distance)
            act.fire = bool(on and me.weapon in AUTO)
            s.shot_now = True        # observed magazine change, not merely another request
            s.note("grenade: gunfire resumed (magazine confirmed)")
            return True
        act.fire = bool(on and (me.weapon in AUTO or not state["pressed"]))
        state["pressed"] = act.fire
        state["attempted"] |= act.fire
        s.next_fire = now            # don't charge a full cadence for an unconfirmed retry
        s.shot_now = False           # retries alone must not teach a bogus blocked sightline
        if act.fire:
            s.note("grenade: retry fire as weapon recovers")
        return True

    def nade_steer(s, now, me, snap, act):
        """(custom, Nov 18) A grenade the plan presses at a man in sight, thrown on its solved arc (brain/nade.py, Halo
        Infinite's way): the press held back while the view turns onto the launch (nade_release presses), the view kept
        there while it leaves the hand. Not in a vehicle, not the pre-nade (its own aim), not before the game's grenade
        physics are learned (the press as before)."""
        job = getattr(s, "nade_job", None)
        if job is None:
            if (not NADE_ARC or not act.grenade or me.vehicle not in (None, -1)
                    or getattr(s, "prenade_st", None) is not None):
                return
            m = nade.model(s.game)
            tid = s.nade_target(now, me, snap, act) if m is not None else None
            if tid is None:
                return                                  # (as before: along the plan's aim)
            job = s.nade_job = dict(t0=now, until=now + NADE_TURN_S, tid=tid, phase="aim", m=m, view=None)
            view = s.nade_plan(me, snap, job)
            if view is not None and not s.nade_facing(me, view):
                view = None
                s.note("grenade: arc outside my view, not thrown")
            if view is None:
                s.nade_job = None
                act.grenade = False
                s.grenade_ready_at = min(s.grenade_ready_at, now + NADE_RETRY)
                if not any(n.startswith("grenade: arc outside") for n in getattr(s, "notes", None) or ()):
                    s.note("grenade: no open arc, not thrown")
                return
            job["view"] = view
        if job["phase"] == "hold":
            if now >= job["until"]:
                s.nade_job = None
                return
            act.yaw, act.pitch = job["view"]
            act.fire = act.grenade = False
            return
        view = s.nade_plan(me, snap, job) if now - job["t0"] > 0.0 else job["view"]
        if view is None or now > job["until"]:
            s.nade_job = None
            act.grenade = False
            s.grenade_ready_at = min(s.grenade_ready_at, now + NADE_RETRY)
            s.note("grenade: could not line the arc up" if view is not None else "grenade: no open arc, not thrown")
            return
        job["view"] = view
        act.yaw, act.pitch = view
        act.fire = act.grenade = False                  # (the press after the turn cap: nade_release)

    def nade_release(s, now, me, act):
        """The solved throw's press, once the capped view is on its launch (NADE_ON); then the view held its delay."""
        job = getattr(s, "nade_job", None)
        if job is None or job["phase"] != "aim" or job["view"] is None:
            return
        yaw, pitch = job["view"]
        if abs(wrap(act.yaw - yaw)) <= NADE_ON and abs(act.pitch - pitch) <= NADE_ON:
            act.grenade, act.fire = True, False
            job["phase"], job["until"] = "hold", now + job["m"]["delay"] + NADE_HOLD
            s.note("grenade: thrown on its arc")

    def nade_target(s, now, me, snap, act):
        """The man a grenade press is at: an enemy believed within the last 3 s, NADE_PICK_R u off, the nearest to the
        plan's aim within NADE_PICK_YAW rad. None: no one (a landing, a counter spot: thrown as before)."""
        best, off_best = None, NADE_PICK_YAW
        src = eye(me)
        for k, b in s.per.beliefs.items():
            if not isinstance(k, int) or now - b.t > 3.0:
                continue
            p = snap.player(k)
            if p is None or not p.alive or p.team == me.team:
                continue
            d = dist(me.pos, b.pos)
            if not (NADE_PICK_R[0] <= d <= NADE_PICK_R[1]):
                continue
            off = abs(wrap(angles_to(src, b.pos)[0] - act.yaw))
            if off <= off_best:
                best, off_best = k, off
        return best

    def nade_plan(s, me, snap, job):
        """The view (yaw, pitch) that throws the job's grenade on an open arc onto its landing short of the man (led by
        nade.LEAD of his way over the flight), the low arc first, the high one if the low is shut; None: neither open,
        out of reach, or a teammate by the landing (nade_clear)."""
        b = s.per.beliefs.get(job["tid"])
        if b is None:
            return None
        m = job["m"]
        src = eye(me)
        T = s.T()
        line = getattr(T, "point_los", None)
        for high in (False, True):
            at, sol, land = b.pos, None, None
            for _ in range(2):                          # (a lead by the flight's time, once refined)
                land = nade.landing_point(src, at)
                sol = nade.solve(src, land, m["speed"], m["gravity"], high=high)
                if sol is None:
                    break
                at = b.pos + Vec(b.vel.x, b.vel.y, 0.0) * (sol[2] * nade.LEAD)
            if sol is None or not s.nade_clear(me, land, snap):
                continue
            if line is not None and not nade.arc_clear(lambda a, c: line(a, c, mode="shot"), src, sol[0], sol[1],
                                                       m["speed"], m["gravity"], sol[2]):
                continue
            return wrap(sol[0] - m.get("yaw_off", 0.0)), sol[1] - m["pitch_off"]
        return None

    @staticmethod
    def nade_facing(me, view):
        """Infinite's facing rule: the throw's direction within 30 degrees of the way the bot faces, on the flat (its
        check is the flat dot product with the facing, cos nade.CONE_COS)."""
        return math.cos(wrap(view[0] - me.yaw)) >= nade.CONE_COS

    def percentage_sniper_shot(s, now, me, snap, act):
        """Apply one intended hit/miss outcome, retained through unacknowledged fire requests.

        Magazine consumption acknowledges shots. Without a decoded magazine, normal cadence
        bounds new rolls; post-grenade retries retain their outcome until recovery ends.
        """
        if me is None or not me.alive or not percentage_sniper(s.p, me):
            s.sniper_roll = None
            return
        mag = s.current_mag(me)
        state = getattr(s, "sniper_roll", None)
        if state is not None and mag != state["mag"]:
            s.sniper_roll = state = None    # observe consumption/reload even between fire requests
        part = getattr(s, "shot_part", None)
        target = snap.player(part[0]) if part else None
        if target is not None and target.vehicle != -1:
            return
        if act.fire and (act.grenade or act.melee or act.weapon >= 0):
            act.fire = s.shot_now = s.fired_last = False  # no unrolled shot during another weapon action
        if not act.fire:
            return
        if target is None or not target.alive:
            act.fire = s.shot_now = s.fired_last = False
            return
        if mag == 0:
            return                      # a trigger may initiate automatic reload, not a shot
        if (state is None or mag != state["mag"]
                or (mag < 0 and now >= state["next_roll"] and getattr(s, "nade_retry", None) is None)):
            state = s.sniper_roll = dict(
                mag=mag, hit=s.rng.random() < SNIPER_HIT_CHANCE[s.p.tier],
                side=s.rng.choice((-1.0, 1.0)), margin=s.rng.uniform(0.9, 1.3),
                next_roll=max(getattr(s, "next_fire", now), now + FIRE_GAP["sniper"]))
        origin, head = head_solution(me, target)
        point = head
        if not state["hit"]:
            yaw, _ = angles_to(origin, head)
            side = state["side"] * state["margin"]
            point = head + Vec(-math.sin(yaw) * side, math.cos(yaw) * side, 0.4)
            s.sniper_missed_last = True
        yaw, pitch = angles_to(origin, point)
        turn = wrap(act.yaw - yaw)
        c, sn = math.cos(turn), math.sin(turn)
        f, st = act.forward, act.strafe
        act.forward = max(-1.0, min(1.0, f * c - st * sn))
        act.strafe = max(-1.0, min(1.0, f * sn + st * c))
        act.yaw, act.pitch = yaw, pitch
        s.note("sniper: intended " + ("hit" if state["hit"] else "miss"))

    def turn_cap(s, me, act, dt):
        """No view turns quicker than the profile's turn speed; the walk is re-aimed from the view it wanted to the view it
        gets, so it still goes where it meant to."""
        dy, dp = wrap(act.yaw - me.yaw), act.pitch - me.pitch
        rate = vehicles.SCORPION_TURN if getattr(s, "scorpion_turn", False) else s.p.turn
        # (custom, Nov 23) a late update turns no more than TURN_STEP_MAX_S's worth, every tier. The game applies a step in
        # one frame: live, SpaghettiBandit's update 0.123 s after its last sent 84 degrees at once (700 deg/s x 0.123 s),
        # 852 deg/s seen by the Data collector (Asylum 20261123-000210, 172.81 s); every tier went past its own speed so
        dt = min(dt, TURN_STEP_MAX_S)
        most = min(s.p.turn, rate) * max(dt, 1e-3)
        turn = math.hypot(dy, dp)
        if turn <= most:
            return
        k = most / turn
        act.yaw, act.pitch = me.yaw + dy * k, me.pitch + dp * k
        if me.vehicle != -1:
            return                             # (a vehicle's throttle is not a walk: it steers toward the view)
        lag = dy * (1.0 - k)                   # how far the view falls short of the one the walk was planned in
        c, sn = math.cos(lag), math.sin(lag)
        f, st = act.forward, act.strafe
        act.forward = max(-1.0, min(1.0, f * c - st * sn))
        act.strafe = max(-1.0, min(1.0, f * sn + st * c))

    def plan(s, now, dt, snap, los, nav, callouts, items=None):
        me = snap.player(s.id)
        act = Action(yaw=me.yaw, pitch=me.pitch)
        s.scorpion_turn = False
        s.item_timers = items or {}
        s.now = now
        s.vehicles_now = getattr(snap, "vehicles", ())     # (move_to: an Elephant's bay, way_in)
        s.assaulting = snap.mode == "invasion" and snap.inv_phase == 3 and snap.inv_attackers == me.team   # (exit_held)
        s.mates_now = [p.pos for p in snap.players if p.team == me.team and p.alive and p.id != s.id]   # (exit_watched)
        s.carrying_now = me.has_flag
        s.planned_jump = False
        s.notes = []                # what overrode the plan this tick (edge guard, unstuck): tools/observer.py
        s.att = None                # what it looks at and why, [kind, what, x, y] (brain/tracefmt.py)
        s.fx = None
        s.shot_part = None
        s.h4_lock = None            # Halo 4 Demon: (target, head) the view locks onto this tick (fight; think)
        s.nav_cmd = None
        s.shot_now = False          # a round left the gun this tick (a held charge is not a shot: dry_fire_check)
        if not me.alive:
            s.charge_since = s.on_since = None
            return act
        if DEAD_SPOTS:
            s.skip_dead_spots()
        if snap.mode == "race" and me.id in snap.race_next:
            # Race (brain/modes.py Race): always this racer's own next gate, read every tick, at the wheel too (the
            # director's role pass is every 2 s: a gate just touched would be driven back to)
            g = snap.race_next[me.id]
            if s.order.role != "runner" or s.order.point is None or dist(s.order.point, g) > 0.1:
                s.order, s.via_left = Order("runner", g), []
            s.drive_to = g
        prev = getattr(s, "last_pos", None)
        s.last_pos, s.last_weapon = me.pos, me.weapon      # for how this life ends (brain/loadouts.py)
        if prev is not None and (me.pos - prev).flat() > 4.0:
            s.came_through(now, me, prev)                  # out of a teleporter: watch its exit
        # an objective lying loose for us to take, or ours lying dropped to return by standing on it (move_to's last steps)
        # (upstream 0.3.0, build 20261118-1525: Headhunter's, the skull lying nearest, skull_point)
        s.grab_point = s.skull_point(now, me, snap) if snap.mode == "headhunter" else s.loose_point(me, snap)
        ret = s.return_point(me, snap) if s.grab_point is None else None
        if ret is not None:
            s.grab_point = ret
        g = s.grab_point if snap.mode != "race" and not me.has_flag and me.vehicle in (None, -1) else None
        s.stay_at = g if g is not None and (me.pos - g).flat() < STAY_R and abs(me.pos.z - g.z) < 2.0 else None
        s.walk_onto = ret if ret is not None else s.stay_at    # walked onto, not loitered round (plan, the objective)
        s.kit.perceive(s, now, me, snap)                   # flares, radar static, decoys, enemy abilities
        s.per.blind, s.per.jammed = now < s.kit.blind_until, now < s.kit.jammed_until
        # sides that change in a match (Halo 3 Juggernaut: a new juggernaut, everyone else allied against him;
        # Infection): a man now on our side is no target, nor a memory to hunt (live: at 60 s every bot still fought the
        # man it had fought before the juggernaut changed, its foes list only the juggernaut)
        allies = {p.id for p in snap.players if p.team == me.team and p.id != me.id}
        for k in [k for k in s.per.beliefs if k in allies]:
            del s.per.beliefs[k]
        if s.goal[0] == "fight" and s.goal[1] in allies:
            s.goal, s.next_decide = ("roam", None), now
        busy = s.goal[0] in ("fight", "retreat")
        s.per.marker_far = s.order.role in ("hunter", "cutoff")     # (custom: the carrier's emblem, MARKER_R)
        # (custom, Nov 25: a Reach Banshee pilot's 3D view, Perception.update; review Nov 26: Reach's Banshee only, every
        # other game's and aircraft's view as before)
        s.per.air_view = s.reach_bomber() and s.piloting(me, snap)
        for e in s.per.update(now, me, snap, los, callouts, game=s.game):
            s.reports.append(("seen", e.id, e.pos, now, busy))
            s.noble_sighted(now, me, e)          # (custom, Nov 22: Noble's pre-aim learning, brain/noble_habits.py)
            if e.has_flag:
                s.reports.append(("flag_carrier", e.id, e.pos, now, busy))
        s.share_sightings(now, me, snap)
        line = getattr(s.per, "shot_line", None)
        if line is not None and line[2] == now and s.map is not None:
            s.T().learn_shot_through(line[0], line[1])   # his round reached us through what the data calls a wall: a
            s.per.shot_line = None                       # fence it does not name (Terrain.learn_shot_through)
        if now < s.next_decide and s.goal[0] != "objective" and s.plant_point(me, snap) is not None:
            s.next_decide = now          # (custom, Nov 18) just came within PLANT_HOLD_R of its goal: plant_hold now
        if now >= s.next_decide:
            fixed_demon = profiles.fixed_demon(s.p)
            s.next_decide = now + s.p.decide * (1.0 if fixed_demon else s.rng.uniform(0.8, 1.3))
            was, s.goal = s.goal, s.decide(now, me, snap)
            if s.goal[0] == "fight" and s.goal != was:
                s.target_at = now              # a new target: held TARGET_HOLD s (pick_target)
        kind, arg = s.goal
        if isinstance(arg, Vec) and kind in ("objective", "item", "hunt", "hold", "patrol"):
            s.headway(now, me, (kind, arg), snap)
        else:
            s.way_key = None        # fighting, driving: the clock starts again when we travel
        if me.vehicle != -1:
            s.drive(now, dt, me, snap, act, nav)
            s.ground_guard(me, act, snap)
            s.air_guard(me, act, snap)
            s.spire_approach(me, act, snap)
            s.air_roof_guard(me, act, snap)
            aim, rec = getattr(s, "bomb_aim", None), getattr(s, "air_rec", None)
            if aim is not None and aim[0] == now and (rec is None or now >= rec[1]):
                # (custom, Nov 25) the bomb selected, its shot 0.25 s off: the nose stays where the run aimed it (his
                # feet), whatever the guards turned it to ("wall ahead, turning to open air" swung it 15-28 deg off him
                # at 414.9 and 476.1 s, live Spire 20261125-183823: the rock he stood by)
                act.yaw, act.pitch = aim[1], aim[2]
                s.note("air: bomb ready, the view held on him" if len(aim) > 3 else "air: bomb up, the nose held on him")
            s.air_snap_bomb(now, me, act, snap)    # (custom, Nov 19: Reach, the bomb on whoever is under the nose)
            s.air_snap_fire(now, me, act, snap)
            if act.fire and getattr(s, "rod", None) is None and s.piloting(me, snap) and s.reach_bomber():
                # (custom, Nov 23, the owner: "I dont care about the plasma cannons. I want them to only use the bomb")
                # a Reach Banshee's trigger is its bomb's shot only (fuel_rod, the bomb selected: s.rod)
                act.fire = False
            s.fire_gate(now, me, act, snap)
            return act
        # on foot: the next seat is a new one, in the same vehicle too (H2A Bloodline s133: out of a Warthog's gun with
        # nobody driving, back in at the wheel, it kept "gunner" and its old seat clock and was out again at once, 162
        # exits in 9 minutes)
        s.seat_for = None
        if kind == "vehicle":
            v = next((v for v in snap.vehicles if v["handle"] == arg), None)
            want = {"ride": "gunner", "board": "passenger"}.get(s.order.role, "driver")   # (board: a passenger seat)
            # (a teammate's on its side or roof is no ride either, nor a wreck or a dud: vehicles.usable)
            # (custom: the wheel of ours a teammate rides the gun of, nobody driving: director.wheel_calls)
            # (custom, Nov 13: or a Wheelman's own pick, not Easy's: Bot.wheel_pick)
            wheel = (want == "driver" and v is not None and v.get("team") == me.team
                     and (s.order.target == arg or (profiles.wheelman(s.p) and s.p.tier != "novice"))
                     and vehicles.wheel_open(v, snap))
            # (custom, Nov 13: not the wheel of a Warthog a Wheelman of ours is on his way to: wheel_yield)
            if v and vehicles.kind_of(v["kind"]) == "mongoose" and s.goose_off_limits(now, me, snap):
                # (custom, Nov 25, the owner) on its way to a Mongoose, an enemy on radar: not getting on, think again
                s.vehicle_until = now
                s.note("mongoose: an enemy on radar, not getting on")
                v = None
            if v and s.dud_check(now, dt, me, v) and (not v["occupied"] or wheel
                                                      or (want != "driver" and v.get("team") == me.team)) \
                    and not (want == "driver" and s.wheel_yield(v)):
                # (the other side's door every 3 s it does not get in: a Falcon's second gun)
                # (upstream 0.3.0, build 20261115-0215: Halo CE, its facing read, the door right by the hull, close)
                ce = s.game == "ce" and bool(v.get("fwd"))
                vp = s.seat_point(v, want, side=1 if getattr(s, "enter_tries", 0) // 90 % 2 == 0 else -1, close=ce)
                vp = s.air_board_point(now, me, v, vp, want)   # (custom, Nov 25: an aircraft from its open side)
                # (custom, Nov 28) a Reach Warthog: to its seat's side and in by that seat's prompt (the owner's seat
                # entries, vehicles.WARTHOG_SEATS: about 1.0 u from each seat; "entering too", his pick)
                hog_in = (s.game == "reach" and want in vehicles.WARTHOG_SEATS
                          and (v["kind"] in vehicles.WARTHOG_KINDS or vehicles.kind_of(v["kind"]) in vehicles.WARTHOG_KINDS)
                          and vehicles.warthog_spot(v, want) is not None)
                if hog_in:
                    vp = Vec(*vehicles.warthog_spot(v, want, vehicles.BOARD_STAND))
                foe = s.vehicle_way_target(now, me, snap, vp)
                if foe is not None:
                    # (custom, Nov 15, the owner: "make bots fight on the way to a vehicle") the fight's aim and trigger
                    # on the man in view, the walk on to the seat, as on a patrol (live Boneyard 20261115-044159: a
                    # Legendary walking to a vehicle took four hits from two men it saw in 0.8 s and died, never firing)
                    s.fight(now, dt, me, snap, foe, act, nav)
                    walk = Action(yaw=act.yaw, pitch=act.pitch)
                    s.move_to(me, vp, walk, nav)
                    angle = walk.yaw - act.yaw
                    c, sn = math.cos(angle), math.sin(angle)
                    act.forward = walk.forward * c - walk.strafe * sn
                    act.strafe = walk.forward * sn + walk.strafe * c
                    act.jump, act.crouch, act.sprint = walk.jump, act.crouch or walk.crouch, False
                    s.note("vehicle: fighting on the way")
                else:
                    s.move_to(me, vp, act, nav)
                    # looking where it goes, the seat at the end (the view stayed where it was: live Boneyard, a bot
                    # walked 6.4 s to a vehicle looking 168 degrees away). A man it watches stays within LOOK_CONE of
                    # the way, and a step 60+ degrees off the view slows while the view comes round, as on any walk
                    # (watching freely, Normal to Legendary walked to vehicles 13-22% of their walking time looking 60+
                    # degrees off their way, Spire King and High Ground, logs/tmp/look_intent.py; the player 9% in all)
                    look = s.look_point(me, vp, nav)
                    if (math.hypot(act.forward, act.strafe) > 0.5 and s.att and s.att[0] in ("watch", "post", "flank")
                            and not str(s.att[1]).endswith("hit") and s.att[1] != "teleporter"):
                        look = s.walk_cone(me, look, act.yaw + math.atan2(act.strafe, act.forward))
                    act.yaw, act.pitch = s.aim.step(now, dt, me, None, look, Vec(), False)
                    if (abs(math.atan2(act.strafe, act.forward)) > math.radians(60) and not s.notes
                            and abs(act.forward) + abs(act.strafe) > 0.1):
                        act.forward, act.strafe = act.forward * 0.3, act.strafe * 0.3
                s.enter_riders = v.get("riders", 0)     # who was in it: tells our seat once in (drive)
                s.enter_want = want                     # the seat it asks for (drive: where that is the one it gets)
                if ce:
                    # (upstream 0.3.0, build 20261115-0215) Halo: CE seats a player by the seat nearest him: Use only by
                    # the hull and nearer the wanted seat's door than any other's (2.2 u from the middle, his bot coming
                    # from behind sat at the gun of an empty Warthog; Nov 15)
                    pts = [s.seat_point(v, k, close=True) for k in ("driver", "passenger", "gunner")
                           if k in ((vehicles.spec(v["kind"]) or {}).get("seats") or ())]
                    near_door = dist(me.pos, Vec(*v["pos"])) < 1.8 and all(
                        dist(me.pos, vp) <= dist(me.pos, q) + 0.05 for q in pts)
                elif hog_in:
                    # (custom, Nov 28) Use only where the seat it wants is the nearest, within BOARD_PRESS_R (was 1.6 u of
                    # its door spot or 2.2 u of the middle, any side)
                    near = vehicles.warthog_nearest(v, (me.pos.x, me.pos.y))
                    near_door = (near is not None and near[0] == want and near[1] <= vehicles.BOARD_PRESS_R
                                 and abs(me.pos.z - v["pos"][2]) < 1.5)
                else:
                    # (custom, Nov 29) a Reach Wraith from up to its own reach (vehicles.REACH_PRESS_R: its hull
                    # keeps a bot out past 2.2 u)
                    mid_r = vehicles.REACH_PRESS_R.get(vehicles.kind_of(v["kind"]), 2.2) if s.game == "reach" else 2.2
                    near_door = dist(me.pos, vp) < 1.6 or dist(me.pos, Vec(*v["pos"])) < mid_r
                if near_door:
                    act.action = int(now * 6) % 2 == 0   # tap action until in: only presses count
                    # which seat (Reach: native fills the enter-seat interaction; a bot's own is empty, so Use alone
                    # entered nothing)
                    s.enter_tries = getattr(s, "enter_tries", 0) + 1
                    seat = vehicles.reach_seat(v["kind"], want, s.enter_tries // 90)   # the next seat every 3 s
                    if seat:
                        act.seat, act.turret = seat
                elif s.vehicle_stalled(now, me, v, vp):
                    s.next_decide = now
                    s.notes.append("vehicle: no way to it, given up")
            else:
                s.next_decide = now          # taken or gone: think again
            s.unstuck(now, me, act, snap)
            return act
        if kind == "board":                  # an enemy's vehicle (board_check): to its driver's seat, Use there
            v = next((v for v in snap.vehicles if v["handle"] == arg), None)
            if v is None or not v.get("occupied") or v.get("team") == me.team or not vehicles.usable(v):
                s.next_decide = now
                return act
            vp = s.seat_point(v, "driver")
            f = v.get("fwd")
            if vehicles.kind_of(v["kind"]) in vehicles.TANKS and f and math.hypot(f[0], f[1]) > 0.1:
                n = math.hypot(f[0], f[1])    # a tank from its front (the player's board, BOARD_FRONT)
                vp = Vec(v["pos"][0] + f[0] / n * BOARD_FRONT, v["pos"][1] + f[1] / n * BOARD_FRONT, v["pos"][2])
            hog = s.hog_board_seat(me, v, arg)   # (custom, Nov 28) a Reach Warthog: a seat with a man in, by its side
            if hog is not None:
                vp = Vec(*vehicles.warthog_spot(v, hog, vehicles.BOARD_STAND))
            s.move_to(me, vp, act, nav)
            act.yaw, act.pitch = s.aim.step(now, dt, me, None, Vec(*v["pos"]), Vec(), False)
            if hog is not None:
                # (custom, Nov 28) Use only inside that seat's prompt, on its side: the seat nearest us is that one, within
                # BOARD_PRESS_R (the owner's Warthog: about 1.0 u from each seat; bots pressed 2.6 u from the middle)
                near = vehicles.warthog_nearest(v, (me.pos.x, me.pos.y))
                press = (near is not None and near[0] == hog and near[1] <= vehicles.BOARD_PRESS_R
                         and abs(me.pos.z - v["pos"][2]) < 1.5)
            else:
                press = dist(me.pos, vp) < 1.8 or dist(me.pos, Vec(*v["pos"])) < 2.6
            if press:
                act.action = int(now * 6) % 2 == 0
                # Use beside it that does not take within BOARD_GIVE_UP: that vehicle is left alone BOARD_BAN s (live
                # Avalanche 064500: #7 pressed Use 1.3 u from a Warthog's seat 200 s, its driver fleeing into a wall
                # the whole time)
                t = getattr(s, "board_try", None)
                if t is None or t[0] != arg:
                    t = s.board_try = (arg, now)
                # (Reach: its boarding seats, a second each; the other games' seat numbers are not Reach's. Halo 4,
                # custom Nov 8: one of its boarding / hijack spots, botcore's pick, vehicles.H4_BOARD_SEAT)
                seat = (vehicles.H4_BOARD_SEAT, False) if s.game == "h4" else vehicles.WARTHOG_BOARD[hog] \
                    if hog is not None else \
                    vehicles.reach_seat(v["kind"], "board" if s.game == "reach" else "driver", int(now - t[1]))
                if seat:
                    act.seat, act.turret = seat
                if now - t[1] > BOARD_GIVE_UP:
                    s.__dict__.setdefault("board_ban", {})[arg] = now + BOARD_BAN
                    s.board_try, s.next_decide = None, now
                    s.note(f"board: the {v['kind']} would not take me, leaving it")
            s.unstuck(now, me, act, snap)
            return act
        patrol_target = None
        patrol_seen = [k for k in s.per.visible_enemies() if not s.air_hold(now, me, snap, k)] \
            if kind == "patrol" else []                      # (custom, Nov 24: an aircraft's held crew left out)
        on_way = s.on_way_target(now, me, snap, kind, arg)   # (custom: a Demon's errand with a man in view, below)
        carry_shot = s.carrier_shot(now, me, snap, kind, arg) if on_way is None and kind != "fight" else None
        if kind == "fight" and s.easy_mover() and EASY_FIGHT_MOVING:
            # (custom, Nov 13, the owner: Easy "roam a lot more actively without stopping"; its shooting need not be
            # good) Easy fights on the move: the aim and trigger its fight's, the feet on to where it roams (it stood
            # 37-65% of its fight time, seven live matches Nov 12). Its own melee, grenade and reload presses stay
            s.fight(now, dt, me, snap, arg, act, nav)
            walk = Action(yaw=act.yaw, pitch=act.pitch)
            s.move_to(me, s.roam(me, now), walk, nav)
            angle = walk.yaw - act.yaw
            c, sn = math.cos(angle), math.sin(angle)
            act.forward = walk.forward * c - walk.strafe * sn
            act.strafe = walk.forward * sn + walk.strafe * c
            act.jump, act.crouch, act.sprint = walk.jump, walk.crouch, False
        elif kind == "fight":
            s.fight(now, dt, me, snap, arg, act, nav)
        elif patrol_seen or on_way is not None or carry_shot is not None:
            patrol_target = (on_way if on_way is not None else carry_shot if carry_shot is not None
                             else s.pick_target(now, me, snap, patrol_seen))
            s.fight(now, dt, me, snap, patrol_target, act, nav)
            if on_way is not None:
                arg = s.detour(now, me, kind, arg)
                s.note("on the way: fighting")
            # Keep the weapon on the threat and turn the walking input toward the patrol waypoint.
            walk = Action(yaw=act.yaw, pitch=act.pitch)
            s.move_to(me, arg, walk, nav)
            angle = walk.yaw - act.yaw
            c, sn = math.cos(angle), math.sin(angle)
            act.forward = walk.forward * c - walk.strafe * sn
            act.strafe = walk.forward * sn + walk.strafe * c
            act.jump, act.crouch, act.sprint = walk.jump, act.crouch or walk.crouch, False
            if carry_shot is not None:
                # (custom, Halo 4 carrier) the run home as it was (its own crouch and sprint); of fight's presses only the
                # aim, the trigger and a melee (the flag's swing): no grenade, ability, Use, reload or switch, any of
                # which could drop the flag. An empty magazine reloads itself on the next pull
                act.crouch, act.sprint = walk.crouch, walk.sprint
                act.grenade = act.equipment = act.ability = act.action = act.reload = False
                act.weapon = -1
                s.note("carrying: shooting on the way home")
        elif kind == "retreat" and s.per.visible_enemies():
            # back off toward safety (a wall between us and them if LiDAR found one) while still
            # shooting at the closest threat; by the nav, a straight line can run into a wall
            t = min(s.per.visible_enemies(), key=lambda k: dist(me.pos, s.per.beliefs[k].pos))
            if profiles.demon_rules(s.p):
                held = s.carried_target(now, snap)     # (Demon: still the man it was fighting, while it sees him)
                if held in s.per.visible_enemies():
                    t = held
            s.fight(now, dt, me, snap, t, act, nav)
            yaw = act.yaw
            s.move_to(me, arg, act, nav)
            act.yaw = yaw
            s.retreat_juke(act)
        else:
            s.engaged_since = s.charge_since = s.on_since = None
            point, post = (arg if isinstance(arg, Vec) else s.roam(me, now)), None
            point = s.detour(now, me, kind, point)
            easy = s.easy_mover()
            if easy and kind == "hunt" and (me.pos - point).flat() < EASY_HUNT_DONE:
                # (custom, Nov 13) where it last knew of him and nobody there: Easy walks on to where it roams instead
                # of standing there looking about (it stood 13-67% of its hunt time, seven live matches Nov 12)
                point = s.roam(me, now)
            small = None                         # the radius of a zone too small to loiter in (below)
            # (a CTF hunter neither: it chases a carrier, or stands on our dropped flag to return it). A runner whose
            # objective is a place to hold (a zone, the hill) works it too: Easy's runners stood on their Invasion
            # territory's middle with no input 44% of their objective time, standing 0.28 to the player's 0.13
            # (Spire); the core, a flag or a bomb is still run at and taken
            held = s.zone_at(snap, point) is not None or (snap.hill is not None and dist(point, snap.hill) < 0.5)
            # (nor a defender going to the dropped core to return it, or one on an objective it stays on: stood on, not
            # loitered round 2.5 u off; live Spire 20261105-143525, the core's defender 1.15-1.36 u off it)
            wo = getattr(s, "walk_onto", None)
            onto = wo is not None and isinstance(arg, Vec) and dist(arg, wo) < 1.0
            if kind == "hold" or (kind == "objective" and (s.order.role not in ("runner", "escort") or held)
                                  and not me.has_flag and not (s.order.role == "hunter" and snap.mode == "ctf")
                                  and not onto):
                on_hill = snap.hill is not None and dist(point, snap.hill) < 0.5      # (the hill holder stays inside it)
                wander = 0.6 * snap.hill_r if on_hill else (4.0 if snap.mode == "slayer" else 2.5)
                nsp = getattr(s, "space", None)
                if nsp is not None and nsp.get("owner") and nsp.get("spot") is not None and dist(point, nsp["spot"]) < 0.5:
                    wander = 1.0       # (custom, Nov 27) on the owner's own spot (noble_rotation), not 4 u round it
                if snap.mode == "infection":
                    # in the hold's room (director: a few entrances), not out of its door; (custom, Nov 24) at a haven
                    # marker or a hot spot too (director: groups of 3), a haven's own size below
                    wander = 1.0
                # a zone to stand in (Invasion territories, Territories, havens): inside its own size. Boneyard's are
                # boxes about 0.9 u from the centre to the edge; 2.5 u of loitering kept attackers outside (live)
                zr = s.zone_at(snap, point)
                if zr is not None and (snap.mode != "invasion" or snap.inv_attackers == me.team):
                    wander = 0.6 * zr
                    small = zr if zr < 1.6 else None
                elif easy and not on_hill:
                    wander = max(wander, EASY_LOITER_R)   # (custom, Nov 13) Easy circles wide about a post, not a zone
                if kind == "objective" and s.order.role == "defender" and snap.mode == "ctf":
                    post, point = point, s.post_loiter(now, me, point)
                else:
                    post, point = point, s.loiter(now, me, point, wander, brisk=easy and not small)
            elif kind == "retreat":
                # recharging in cover: watch out of it, not the wall it hides behind
                post = point
            s.move_to(me, point, act, nav)
            if kind == "retreat" and getattr(s, "mend", None) is not None and (me.pos - point).flat() < 1.0:
                act.crouch = True     # Demon mending in cover: crouched, off the enemy's motion tracker
                act.sprint = False
            gate = s.tele_watching(now)
            if gate is not None and (me.pos - gate).flat() >= 2.0:
                act.forward = act.strafe = 0.0      # off the teleporter's exit: it stands and watches it (look_point)
                act.sprint = False
            if small and (me.pos - post).flat() < small + 0.3 and abs(act.forward) + abs(act.strafe) < 0.2:
                s.zone_shuffle(now, me, post, act)
            if (s.p.jump > 0 and me.vel.flat() > 2.0 and not s.planned_jump and not getattr(s, "route", None)
                    and s.rng.random() < HOP_RATE * dt * s.p.jump * (0.5 + s.p.jumpy)):
                act.jump = True    # a hop on the run (Easy never: jump skill 0); the edge guard stops one
                                   # at a drop
            elif (s.p.jump > 0 and me.vel.flat() < 0.5 and kind in ("hold", "objective") and not s.planned_jump
                  and s.rng.random() < IDLE_JUMP * dt * s.p.jump * (0.3 + s.p.jumpy)):
                act.jump = True    # a jump for nothing while it waits about
            s.aim.whip = 0.0
            look = s.look_point(me, point, nav, post)
            ck = getattr(s, "commit_carry", None)
            cb = s.per.beliefs.get(ck) if kind == "hunt" and ck is not None and profiles.demon_rules(s.p) else None
            if cb is not None and isinstance(arg, Vec) and (arg - cb.pos).flat() < 4.0:
                # (custom, Nov 13) a Demon hunting the man it fought: its eyes on where it believes he is, chest high,
                # not along its path (where he peeks from)
                look = cb.pos + Vec(0.0, 0.0, 0.35)
                s.att = ["commit", ck, round(cb.pos.x, 1), round(cb.pos.y, 1)]   # (not walk_cone's: the whole turn)
            glance = s.dot_glance(now, me)          # (custom: Demon, a radar dot close behind it: a look its way)
            if glance is not None:
                look = glance
            noble_eyes = profiles.fixed_noble(s.p)
            if noble_eyes:
                look = s.noble_head_height(look)   # (custom, Nov 20: Noble pre-aims a standing man's head, not the floor)
            # a person's eyes go up and down as he moves: a ledge, the floor above, a doorway, the ground ahead. Bots
            # held one height (look pitch spread 4.7 degrees to the player's 9.5, live Spire): a new height every
            # 1.2-3.5 s, -9 to +11 degrees, carried by the aim's own smoothing (not Noble's: noble_head_height)
            if now >= getattr(s, "pitch_next", 0.0):
                s.pitch_next, s.pitch_off = now + s.rng.uniform(1.2, 3.5), math.radians(s.rng.uniform(-7.5, 9.0))
            dl = (look - me.pos).flat()
            if dl > 1.0 and not noble_eyes:
                look = Vec(look.x, look.y, look.z + dl * math.tan(getattr(s, "pitch_off", 0.0)))
            # (the quick turn only on the move with no man half-noticed: standing at spawn it swung away from the
            # enemy in front before it could see him, tools/test_focus.py)
            walking = math.hypot(act.forward, act.strafe) > 0.5
            if (walking and s.att and s.att[0] in ("watch", "post", "flank") and not str(s.att[1]).endswith("hit")
                    and gate is None and glance is None):   # (off a teleporter's exit it backs away already turned to it)
                # walking, a person looks about where he goes and glances, he does not walk on looking 60+ degrees away
                # (live Spire: 43k walking ticks slowed to 0.3 by the turn rule below while watching a man, a radar
                # dot, a post's sightline or a flank; speed varying 0.36 to the player's 0.23). Shot at: the whole turn
                # (whip)
                look = s.walk_cone(me, look, act.yaw + math.atan2(act.strafe, act.forward))
            # (the quick turn also when it is told to walk but slowed by the turn rule below: under 1 u/s it never came)
            s.aim.quick_ok = (me.vel.flat() > 1.0 or walking) and not s.per.pending
            # (upstream 0.3.0, build 20261112-1507) a man to shoot on the way (walk_fire; Easy to Legendary, never
            # profiles.demon_rules): its aim is the fight's, one aim step a tick (a second one, the look's first,
            # spoilt the swing's timing: his test_fluidity_fixes 9)
            shoot = gate is None and s.walk_target(now, me, act) is not None
            if not shoot:
                act.yaw, act.pitch = s.aim.step(now, dt, me, None, look, Vec(), False)
            pre = kind != "retreat" and s.prenade(now, dt, me, snap, act)   # (custom, Nov 13: Legendary, Blind,
                                                                             # Demon; its view and feet while on)
            arr = getattr(s, "arrive", None)       # Heroic and up: a grenade onto a landing he is 0.8-2.5 s from (a lift
            if (arr is not None and s.att and s.att[1] == "landing" and s.p.tier in ("strong", "top", "demon")   # exit: INTER-LIFT-02)
                    and now >= s.grenade_ready_at and 0.8 <= arr[1] - now <= 2.5 and 6.0 < dist(me.pos, arr[0]) < 18.0
                    and abs(wrap(angles_to(eye(me), arr[0])[0] - act.yaw)) < 0.3 and s.nade_clear(me, arr[0], snap)):
                act.grenade, s.grenade_ready_at = True, now + s.rng.uniform(5, 10)
                s.notes.append("grenade: onto the landing")
            # walking 60+ degrees off where it looks (a new goal behind it, the view still swinging round): slow down
            # until it faces the way, as a person turns and then walks (Cyberdyne sims: the median command on such
            # ticks pointed 116 degrees off the view) (not on the steps move_to places exactly: a run-up, a take-off,
            # onto an objective. Spire, live and sim: the carrier faced the jump's landing and backed to its take-off
            # at 0.3, 200 s on the top; the attackers' last steps onto the core's stand ring were too slow to hop it)
            off = abs(math.atan2(act.strafe, act.forward)) if abs(act.forward) + abs(act.strafe) > 0.1 else 0.0
            # (75 degrees before: walking 60+ degrees off the view 16% of the time to the player's 9%, live Spire)
            if (off > math.radians(60) and not s.notes and now >= getattr(s, "exact_until", 0.0) and gate is None
                    and glance is None   # (a Demon's glance at a dot: it runs on at full speed, dot_glance)
                    and not (s.att and s.att[0] == "radar")   # (and its watch on a radar threat: on its way at full
                                                               # speed, its aim held on his corner: radar_threat)
                    and not shoot):                            # (shooting on the way: walks on at full speed)
                act.forward, act.strafe = act.forward * 0.3, act.strafe * 0.3
            # a man in front: shot on the way (upstream 0.3.0; not over a pre-nade's throw, which keeps its view)
            fired = shoot and not pre and s.walk_fire(now, dt, me, snap, act, nav)
            if kind == "hold" and not fired:
                act.crouch = s.p.crouchy > 0.5 and dist(me.pos, point) < 1.5
            if (kind == "objective" and snap.mode != "slayer" and s.p.tactics > 0.15 and now >= s.grenade_ready_at
                    and not pre and not me.has_flag and me.weapon not in LUNGE   # (a Flood: 15 throws into its run, live Adrift)
                    and s.rng.random() < OBJ_NADE * dt * s.p.grenades):
                # a grenade at the objective as it goes in: at a man believed there (seen, heard or called out in the
                # last 3 s, 8-20 u off) who is about where it looks, with no teammate by him (Invasion territories, a
                # flag room: people throw first, the player 2.37 a minute; Legendary 0.56 on Spire)
                for k, b in s.per.beliefs.items():
                    if (isinstance(k, int) and now - b.t < 3.0 and 8.0 < dist(me.pos, b.pos) < 20.0
                            and dist(b.pos, point) < 8.0
                            and abs(wrap(angles_to(eye(me), b.pos)[0] - act.yaw)) < 0.5
                            and s.nade_clear(me, b.pos, snap)):
                        act.grenade, s.grenade_ready_at = True, now + s.rng.uniform(5, 10)
                        s.notes.append("grenade: into the objective")
                        break
            if kind == "objective" and snap.ball is not None and snap.ball_carrier is None and dist(me.pos, snap.ball) < 1.2:
                s.take(me, act, snap.ball)     # pick up the ball
            if kind == "item" and dist(me.pos, point) < 1.2:
                key = (round(point.x), round(point.y))
                took = getattr(s, "took_at", None)
                if now < getattr(s, "rearm_skip", {}).get(key, 0.0):
                    pass                        # (taken or tried here: no press until the skip runs out, whatever the goal)
                elif took is not None and took[0] == key and tuple(me.weapons) != took[1]:
                    # the swap went through (the hands changed): no more presses for a gun here, the one put down lies
                    # on the same spot (pressed on, the two swapped back and forth: live Spire 137.8-138.4 s,
                    # Warthog_2's rifle and the gun he took swapped 10 times in 0.7 s)
                    s.rearm_skip = getattr(s, "rearm_skip", {})
                    s.rearm_skip[key] = now + 30.0
                    DEAD_SPOTS.pop(((s.map or {}).get("name"), key), None)   # (a gun that can be taken: not dead)
                    k = next((k for k, it in enumerate(s.map.get("items", [])) if it["pos"] == point), None)
                    if k is not None:
                        s.item_skip[k] = now + 30.0
                    s.next_decide, s.took_at = now, None
                else:
                    if took is None or took[0] != key:
                        s.took_at = (key, tuple(me.weapons))
                    drop = s.gun_to_drop(me, kind, point)
                    ready = drop is None or [w for w in me.weapons if w != "none"][drop] == me.weapon
                    # (custom, Nov 8) Halo 4 takes a gun on a held Use, as its prompt says: bots tapping it 0.45 u from a
                    # drop pod's rockets for 3 s, the gun to swap out in hand, took nothing (Blood Crash 20261108-013418,
                    # 109-112 s and 228-231 s; the owner: "bots struggling to pick up the ordnance drop")
                    held = s.game == "h4"
                    act.action = ready and (held or int(now * 6) % 2 == 0)   # tap: a press counts once the weapon is in
                                                                    # reach (holding the gun to swap out: gun_to_drop)
            if kind == "item" and (me.pos - point).flat() < 1.5:
                s.item_wait = getattr(s, "item_wait", None) or now
                if now - s.item_wait > 4.0:         # here, nothing to take (or out of reach): move on
                    k = next((k for k, it in enumerate(s.map.get("items", [])) if it["pos"] == point), None)
                    if k is not None:
                        s.item_skip[k] = now + 30.0
                    else:                           # a dropped gun (upgrade_point, rearm_point): not again soon
                        s.rearm_skip = getattr(s, "rearm_skip", {})
                        spot = (round(point.x), round(point.y))
                        s.rearm_skip[spot] = now + 30.0
                        if s.game == "h4":          # (custom, Nov 10: DEAD_SPOTS, for every bot)
                            dk = ((s.map or {}).get("name"), spot)
                            DEAD_SPOTS[dk] = DEAD_SPOTS.get(dk, 0) + 1
                    s.next_decide, s.item_wait = now, None
            else:
                s.item_wait = None
        # (custom, Nov 17) dropped to fight (flag_fight): not taken again at its feet until the fight is over
        flag_phase = s.flag_fight_phase(now, me, snap)
        fighting_for_it = flag_phase in ("drop", "fight")
        on_flag = bool(snap.flags) and not me.has_flag and not fighting_for_it and any(
            t != me.team and f.state != "carried" and dist(me.pos, f.pos) < 1.2 for t, f in snap.flags.items())
        if me.weapon != getattr(s, "last_wpn", None):
            s.last_wpn, s.wpn_changed = me.weapon, now
        # (only a read that just turned: a gun the map's names do not cover reads "unknown" all along, and a runner with
        # one stood on their flag 40 s never pressing Use, live Boardwalk: no red flag run all match)
        # the Invasion core just left our hands: the weapon read shows a gun again before the carrier read clears (0.4-0.6 s)
        # and the quiets below held the re-take 1.5 s more (live Boneyard B12 527.3 s: the carrier fought 0.3 u off the
        # dropped core and died without taking it back; it lay loose 120 s)
        core_out = (snap.mode == "invasion" and me.weapon not in ("unknown", "flag")
                    and s.wpn_changed > getattr(s, "use_quiet_until", 0.0) - 1.5)
        if core_out:
            s.flag_quiet_until = 0.0
        elif me.has_flag or (on_flag and me.weapon in ("unknown", "flag") and now - s.wpn_changed < 1.0):
            # it is in our hands: the weapon read shows it the tick it happens, the flag read 0.4-0.6 s later. Until
            # then no Use and no weapon switch: in Reach either one drops the flag and the held Use took it again, the
            # gun in hand flipping flag / rifle every tick
            s.flag_quiet_until = now + 1.5
        if on_flag and now >= getattr(s, "flag_quiet_until", 0.0):
            # on an enemy flag: take it whatever the goal (a fight on their stand too)
            s.take(me, act, next(f.pos for t, f in snap.flags.items()
                                 if t != me.team and f.state != "carried" and dist(me.pos, f.pos) < 1.2))
        if (me.has_flag and not core_out) or (snap.mode == "invasion" and snap.inv_phase == 3 and me.weapon == "unknown"
                                              and now - s.wpn_changed < 1.0):   # (just turned: an unnamed gun is "unknown")
            s.use_quiet_until = now + 1.5   # just carrying: no Use on a read that lags behind the carry (the core in hand
                                            # reads "unknown" 0.5 s before the carrier read: Use dropped it)
        elif core_out:
            s.use_quiet_until = 0.0
        spot = None if me.has_flag or fighting_for_it else (s.on_loose_objective(me, snap)
                                                            or s.use_flag_point(me, snap, s.game))
        if spot is not None and now >= getattr(s, "use_quiet_until", 0.0):
            s.take(me, act, spot)  # on a bomb / stockpile flag / the Invasion core: take it (live: stood on the core)
        # carrying: no gun, but the flag or ball swings: hit a man at arm's length (one press a swing). Not the Invasion
        # core: a melee press drops it (live: 18 of 18 carrier melees on Spire, 2 of 2 on Boneyard ended the carry within
        # 1 s, logs/tmp/invasion_regress/melee_drop.py; Breakpoint's bomb 0 of 12, CTF flags 0 of 42)
        plant_kept = None           # (custom, Nov 18) planting: the walk onto the goal, put back after (plant_stay)
        if kind == "objective" and s.plant_point(me, snap) is not None:
            plant_kept = (act.yaw + math.atan2(act.strafe, act.forward), min(1.0, math.hypot(act.forward, act.strafe)),
                          act.sprint)
        if me.has_flag and not (snap.mode == "invasion" and not snap.inv_bomb):
            close = [k for k in s.per.visible_enemies() if dist(me.pos, s.per.beliefs[k].pos) < MELEE_R]
            if close and now >= getattr(s, "melee_at", 0.0):
                b = s.per.beliefs[min(close, key=lambda k: dist(me.pos, s.per.beliefs[k].pos))]
                act.yaw, act.pitch = angles_to(eye(me), b.pos + Vec(0, 0, 0.35))
                act.melee, s.melee_at = True, now + s.rng.uniform(0.6, 0.9)
                s.notes.append("carrier melee")
        if snap.mode == "race" and kind in ("fight", "retreat") and me.id in snap.race_next and me.vehicle in (None, -1):
            # a racer shoots on its way and does not stop to duel or hide (RACE-01; live Rat Race, 16 players: 9-21
            # kills and 0 laps each in 3 min): the walk goes on to its gate, the aim and trigger stay on the man
            walk = Action(yaw=act.yaw, pitch=act.pitch)
            s.move_to(me, snap.race_next[me.id], walk, nav)
            h, m = walk.yaw + math.atan2(walk.strafe, walk.forward), min(1.0, math.hypot(walk.forward, walk.strafe))
            act.forward, act.strafe, act.jump = m * math.cos(h - act.yaw), m * math.sin(h - act.yaw), act.jump or walk.jump
            s.notes.append("race: shooting on the way")
        elif kind == "fight" and snap.mode == "invasion" and s.pressing(me, snap) and me.vehicle in (None, -1) \
                and not me.has_flag and isinstance(arg, int) and arg in s.per.beliefs:
            # an attacker on the clock shoots on its way to the territory / the core, as the racer does: the aim and
            # trigger on the man, the walk to the objective. Only for a man 6 u off or more, and not inside its zone
            # (keep_in_zone holds it there). A Spire Invasion playtest 20261105-233940 at 297.9 s (flagged: the
            # attackers only fought and ignored the objective): phase 2's attackers stood 15-30 u off their territory
            # half the time, 7% in 6 u of it, and picked a fight there 27% of the time (a goal of objective never shoots)
            pt = s.order.point if s.order.point is not None else s.objective_point(me)
            zr = s.zone_at(snap, pt) if pt is not None else None
            if pt is not None and dist(me.pos, s.per.beliefs[arg].pos) > 6.0 and dist(me.pos, pt) > (zr or 2.0):
                walk = Action(yaw=act.yaw, pitch=act.pitch)
                s.move_to(me, pt, walk, nav)
                h, m = walk.yaw + math.atan2(walk.strafe, walk.forward), min(1.0, math.hypot(walk.forward, walk.strafe))
                act.forward, act.strafe, act.jump = m * math.cos(h - act.yaw), m * math.sin(h - act.yaw), act.jump or walk.jump
                s.notes.append("invasion: shooting on the way")
        used = s.kit.act(s, now, dt, me, snap, act)       # equipment / ability, and steering clear of mines
        if used:
            s.notes.append(used)
        s.noble_sprint_off(now, me, act, kind)            # (custom, Nov 21: a sprint left on blocks every shot)
        s.peek_shuffle(now, me, act, kind, arg)           # (custom, Nov 22: no standing still waiting out a peek)
        s.space_shuffle(now, me, act, kind, arg)          # (custom, Nov 22: nor on a Take Space spot)
        s.give_way(me, snap, act)
        s.crouch_spots(me, act)
        s.own_grenade(now, me, act)
        if kind == "fight":
            # (after the kit's dash, the give-way and the grenade step: live B15 holders still left 1.4-2.4 u fighting
            # with the clamp in the fight alone; the evade and the give-way stepped them out after it)
            s.keep_in_zone(me, snap, act)
        s.enemy_grenade(now, me, act, snap)    # (custom, Nov 18: after the zone's clamp, a frag outranks the post)
        s.plant_stay(me, snap, act, plant_kept)    # (custom, Nov 18: planting, a frag does not: the owner's call)
        s.obstacle_guard(now, me, act, snap)
        press = getattr(s.kit, "press", None)
        if act.equipment and press is not None and press[0] == "sprint" and abs(act.strafe) > 0.1:
            # giving way or stepping round a wall after the kit stepped it aside: a strafe ends Reach's sprint, so the
            # step is steered instead. Not the unstuck wiggle: an escape
            Kit.sprint_steer(dt, me, act)
        s.unstuck(now, me, act, snap)
        s.no_wall_jump(me, act)
        s.edge_guard(now, me, act)
        s.on_sight_fire(now, me, act, snap)    # (custom, Nov 22: a man in the crosshair is shot, whatever the plan)
        s.fire_gate(now, me, act, snap)
        s.fired_last = s.shot_now
        if s.shot_now:
            s.last_shot_t = now
        weapon_goal = ("fight", patrol_target) if patrol_target is not None else (kind, arg)
        act.weapon = s.choose_weapon(now, me, *weapon_goal, snap)
        s.learn_mags(me)
        if now < getattr(s, "flag_quiet_until", 0.0):
            act.weapon, act.action, act.reload = -1, False, False     # the flag just came into our hands (above)
        elif act.weapon < 0 and weapon_goal[0] != "fight" and not me.has_flag:
            # (custom, Nov 8: in a retreat too, nobody in view: the owner's "reload when they have the time, like
            # retreating, or patrolling, whenever they arent fighting"; reload_check holds it while a man is in view or
            # rounds are coming in)
            s.reload_check(now, me, act, snap)
        s.flag_fight_press(now, me, act, flag_phase)   # (never within FLAG_FIGHT_HOME of home: the goal's drop is apart)
        s.stockpile_drop(now, me, snap, act)
        return act

    def stockpile_drop(s, now, me, snap, act):
        """(custom, Nov 13, owner: "drop the flag once they get to the capture point and go capture others") Stockpile,
        carrying a flag on foot within STP_DROP_R of our goal's centre (STP_DROP_DZ of its floor): it drops it there, by
        the keys a player drops it with, tapped in turn until it is gone (STP_DROP_TAPS: the weapon switch, then Use; the
        note says which, so a trace shows the one that worked). It then lies in our goal, which the director no longer
        counts loose (2 u), and the bot is free for the next one. Live Launch Station 20261113-220813: carriers stood 0.1 u
        from the goal's centre holding it until killed, up to 32 s. 20261113-223850: a weapon slot set (act.weapon) every
        tick in the goal for seconds did not drop it (the game keeps the flag in hand against a slot choice)."""
        if snap.mode != "stockpile" or not me.has_flag or me.vehicle not in (None, -1):
            s.stp_drop_t0 = None
            return False
        goals = (getattr(snap, "obj_goals", None) or {}).get(me.team) or []
        if not any((me.pos - g).flat() <= STP_DROP_R and abs(me.pos.z - g.z) < STP_DROP_DZ for g in goals):
            s.stp_drop_t0 = None
            return False
        act.weapon, act.action, act.cycle, act.reload = -1, False, False, False
        # (owner, Nov 13: "theyre running and then switching weapons so the flag is thrown a little too far ... stop in
        # the capture zone then switch weapons so momentum doesnt carry the flag") stand still first: no walk, sprint or
        # jump, and the tap only once it has been still STP_SETTLE s
        act.forward = act.strafe = 0.0
        act.sprint = act.jump = False
        v = getattr(me, "vel", None)
        if v is not None and v.flat() > STP_STILL_V:
            s.stp_drop_t0 = None
            s.note("stockpile: stopping in our goal to drop the flag")
            return True
        t0 = getattr(s, "stp_drop_t0", None)
        if t0 is None:
            t0 = s.stp_drop_t0 = now
        if now - t0 < STP_SETTLE:
            s.note("stockpile: still in our goal, about to drop the flag")
            return True
        phase = (now - t0 - STP_SETTLE) % STP_DROP_CYCLE
        for start, key in STP_DROP_TAPS:
            if start <= phase < start + STP_DROP_TAP:
                setattr(act, key, True)
                s.note(f"stockpile: dropping the flag in our goal ({key})")
                return True
        s.note("stockpile: dropping the flag in our goal (between taps)")
        return True

    def flag_home(s, me, snap):
        """Where this carrier scores: Stockpile its own goal nearest it, Assault the enemy goal nearest it
        (modes.carry_goal), CTF its order's point."""
        if snap.mode in ("stockpile", "assault"):
            from .modes import carry_goal
            return carry_goal(snap.mode, snap, me.team, me.pos)
        return s.order.point

    @staticmethod
    def single_bomb(snap):
        """(custom, Nov 18) Assault with one bomb in play: Neutral Bomb's (nobody's, team 8) or One Bomb's (modes.one_bomb:
        the attackers' goal dropped, one goal left to plant on). Two-bomb Assault shows two bombs and two goals: False."""
        items = getattr(snap, "obj_items", None) or []
        if snap.mode != "assault" or len(items) != 1:
            return False
        return items[0].get("team", 8) == 8 or len(getattr(snap, "obj_goals", None) or {}) == 1

    def plant_point(s, me, snap):
        """(custom, Nov 18) Assault, carrying the bomb on foot within PLANT_HOLD_R of the goal it plants on: that goal
        (modes.carry_goal); else None."""
        if snap.mode != "assault" or not me.has_flag or not me.alive or me.vehicle not in (None, -1):
            return None
        from .modes import carry_goal
        g = carry_goal("assault", snap, me.team, me.pos)
        # (custom, Nov 23) on the goal's own floor (PLANT_HOLD_DZ): 4 u in a straight line held a carrier on the floor
        # 3.4 u under Powerhouse's roof goal "planting", walking at it from below (the owner: "they try to go to the floor
        # to plant below")
        return (g if g is not None and (me.pos - g).flat() <= PLANT_HOLD_R and abs(me.pos.z - g.z) <= PLANT_HOLD_DZ
                else None)

    def plant_hold(s, now, me, snap, scores):
        """(custom, Nov 18, owner: "the bomb planter doesnt leave the bomb site if theyre planting or within 4 units of
        planting to avoid a fight. That should be the only priority") decide's last word within PLANT_HOLD_R of the goal:
        the plant only, every fight, retreat, regroup and hunt dropped, and a drop to fight not yet made called off."""
        g = s.plant_point(me, snap)
        if g is None:
            return False
        ff = getattr(s, "flag_fight", None)
        if ff is not None and ff["dropped"] is None:
            s.flag_fight = None
        scores.clear()
        scores[("objective", g)] = PLANT_HOLD_SCORE
        s.note("bomb: planting, nothing else")
        return True

    def plant_stay(s, me, snap, act, kept):
        """(custom, Nov 18) plan's part of plant_hold: kept is the move toward the goal (world heading, magnitude,
        sprint) from before the carrier's swing, the kit, the give-way and a grenade's step; it is put back, turned to
        the view's yaw now."""
        if kept is None:
            return
        h, m, sprint = kept
        fwd, strafe = m * math.cos(h - act.yaw), m * math.sin(h - act.yaw)
        if abs(fwd - act.forward) + abs(strafe - act.strafe) > 0.05:
            act.forward, act.strafe, act.sprint = fwd, strafe, sprint
            s.note("bomb: planting, staying on the goal")

    def flag_man(s, now, me, snap):
        """The enemy to fight for a flag_fight: the nearest known within FLAG_FIGHT_KNOWN_S (seen, a dot, a hit) within
        FLAG_FIGHT_R, alive; None."""
        best = None
        for k, b in s.per.beliefs.items():
            p = snap.player(k) if isinstance(k, int) else None
            if p is None or not p.alive or p.team == me.team or now - b.t >= FLAG_FIGHT_KNOWN_S:
                continue
            d = dist(me.pos, b.pos)
            if d < FLAG_FIGHT_R and (best is None or d < best[0]):
                best = (d, k)
        return best[1] if best else None

    def flag_dropped_at(s, me, snap, at):
        """The flag it dropped, lying loose within FLAG_BACK_R of where it dropped it: CTF the other team's flag, not
        carried or home; Stockpile the nearest loose flag not in our goal; Assault the bomb loose, not armed. None (taken,
        home, gone)."""
        if snap.mode == "ctf":
            f = (snap.flags or {}).get(1 - me.team % 2)
            ok = f is not None and f.state == "dropped" and dist(f.pos, at) < FLAG_BACK_R
            return f.pos if ok else None
        goals = ((getattr(snap, "obj_goals", None) or {}).get(me.team) or []) if snap.mode == "stockpile" else []
        loose = [it["pos"] for it in (getattr(snap, "obj_items", None) or []) if it.get("carrier") is None
                 and it.get("armed") is None
                 and dist(it["pos"], at) < FLAG_BACK_R and not any(dist(it["pos"], g) < 2.0 for g in goals)]
        return min(loose, key=lambda q: dist(q, at)) if loose else None

    def flag_fight_check(s, now, me, snap):
        """(custom, Nov 17, owner: "they just let me kill them for free because they ignore anything but running the
        flag") Reach CTF and Stockpile, carrying on foot: hurt within FLAG_FIGHT_HURT_S by losses that would empty it
        within FLAG_FIGHT_DIE_S and before it walks home (FLAG_FIGHT_SPEED), home beyond FLAG_FIGHT_HOME, a man known
        within FLAG_FIGHT_R: it is dying with the flag anyway, so it drops it and fights him (s.flag_fight; the flag lies
        where it would have fallen). Not within FLAG_FIGHT_AGAIN of the last. (custom, Nov 18) Assault too with one bomb
        in play (single_bomb: Neutral Bomb, One Bomb), home the goal it plants on."""
        if (getattr(s, "flag_fight", None) is not None or s.game != "reach"
                or (snap.mode not in ("ctf", "stockpile") and not s.single_bomb(snap))
                or not me.has_flag or not me.alive or me.vehicle not in (None, -1)
                or now < getattr(s, "flag_fight_next", 0.0)):
            return False
        lost = sum(x for t, x in getattr(s.per, "losses", []) if now - t < FLAG_FIGHT_HURT_S)
        if lost <= 0.0:
            return False
        if snap.mode == "assault":
            # (custom, Nov 23, the owner: "Make it to where they drop it when theyre shot to fight back? And keep the
            # within 4u rule") the bomb's carrier drops it at any hit, not only one that would empty it: Launch Station
            # 20261123-142103 saw 3 drops in 11 carriers' deaths, most from 1.25-2.0 to dead within a quarter-second
            # read. Never within PLANT_HOLD_R of its goal (plant_point: there it plants, plant_hold)
            if s.plant_point(me, snap) is not None:
                return False
            man = s.flag_man(now, me, snap)
            if man is None:
                return False
            s.flag_fight = dict(man=man, t0=now, at=Vec(me.pos.x, me.pos.y, me.pos.z), dropped=None, back=None)
            s.note(f"flag: dropping the bomb to fight #{man} (shot: {lost:.2f} in {FLAG_FIGHT_HURT_S:.1f} s)")
            return True
        home = s.flag_home(me, snap)
        far = dist(me.pos, home) if home is not None else 99.0
        empty = (me.shield + me.health) / (lost / FLAG_FIGHT_HURT_S)
        if far <= FLAG_FIGHT_HOME or empty >= min(FLAG_FIGHT_DIE_S, far / FLAG_FIGHT_SPEED):
            return False
        man = s.flag_man(now, me, snap)
        if man is None:
            return False
        s.flag_fight = dict(man=man, t0=now, at=Vec(me.pos.x, me.pos.y, me.pos.z), dropped=None, back=None)
        s.note(f"flag: dropping it to fight #{man} (empty in {empty:.1f} s, home {far:.0f} u)")
        return True

    def flag_fight_phase(s, now, me, snap):
        """Where a flag_fight stands: "drop" (the switch tapped, the flag still in hand), "fight" (dropped, the man alive
        and known within FLAG_FIGHT_LOST, under FLAG_FIGHT_HOLD), "back" (going for the flag while it lies there,
        FLAG_BACK_S), else None: over (taken again, gone, the drop failed after FLAG_FIGHT_DROP_S, dead)."""
        ff = getattr(s, "flag_fight", None)
        if ff is None:
            return None
        phase = None
        if not me.alive:
            pass
        elif ff["dropped"] is None:
            if not me.has_flag:
                ff["dropped"] = now
                s.drop_ready = now + drop_ready_s(me.weapon)   # (custom, Nov 24: the gun's first round, drop_ready_wait)
            elif now - ff["t0"] <= FLAG_FIGHT_DROP_S:
                return "drop"
        if me.alive and ff["dropped"] is not None and not me.has_flag:
            man, b = snap.player(ff["man"]), s.per.beliefs.get(ff["man"])
            if (ff["back"] is None and man is not None and man.alive and b is not None
                    and now - b.t < FLAG_FIGHT_LOST and now - ff["dropped"] < FLAG_FIGHT_HOLD):
                return "fight"
            ff["back"] = ff["back"] if ff["back"] is not None else now
            if now - ff["back"] < FLAG_BACK_S and s.flag_dropped_at(me, snap, ff["at"]) is not None:
                phase = "back"
        if phase is None:
            s.flag_fight, s.flag_fight_next = None, now + FLAG_FIGHT_AGAIN
        return phase

    def flag_fight_scores(s, now, me, snap, scores):
        """decide's part of a flag_fight: the man fought at FLAG_FIGHT_SCORE while it drops and fights, the flag gone
        back for at FLAG_BACK_SCORE after."""
        s.flag_fight_check(now, me, snap)
        phase = s.flag_fight_phase(now, me, snap)
        if phase in ("drop", "fight"):
            key = ("fight", s.flag_fight["man"])
            scores[key] = max(scores.get(key, 0.0), FLAG_FIGHT_SCORE)
        elif phase == "back":
            key = ("objective", s.flag_dropped_at(me, snap, s.flag_fight["at"]))
            scores[key] = max(scores.get(key, 0.0), FLAG_BACK_SCORE)
            s.note("flag: back for it")

    def flag_fight_press(s, now, me, act, phase):
        """plan's part: while dropping, the weapon switch tapped (FLAG_FIGHT_TAP, again at FLAG_FIGHT_RETAP while the flag
        is still in hand: the weapon read shows the gun the tick it drops, the carrier read 0.4-0.6 s later), no Use."""
        if phase != "drop" or not me.has_flag:
            return
        k = now - s.flag_fight["t0"]
        in_hand = me.weapon in ("flag", "unknown")
        act.cycle = k < FLAG_FIGHT_TAP or (in_hand and FLAG_FIGHT_RETAP <= k < FLAG_FIGHT_RETAP + FLAG_FIGHT_TAP)
        act.action = False
        s.note(f"flag: dropped to fight #{s.flag_fight['man']}")

    def learn_mags(s, me):
        """Every gun's fullest magazine, learned every tick, fights too (reload_check reads it). Learned between fights
        only, the first magazine seen after a kill (3 rounds) read as full and was never reloaded (the collaborator's
        fork, 3f96e8e)."""
        top = s.__dict__.setdefault("mag_max", {})
        for w, m in zip(me.weapons, me.mag):
            if m > 0:
                top[w] = max(top.get(w, 0), m)

    def reload_check(s, now, me, act, snap=None):
        """Reload between fights, never with a man in view (guide 03: "the bot reloads after every kill, never
        with an enemy in view"), once the magazine is down to RELOAD_TOP_OFF of the most it has held and rounds are
        left in reserve. Halo reloads an empty magazine by itself on the next trigger pull. (Custom, Nov 8: topped off
        at 80%, not 40%, and not while rounds are coming in from a man unseen (RELOAD_QUIET): the owner met "too many
        bots that reload mid fight", each starting the next fight on a part-spent magazine.)"""
        if me.weapon not in me.weapons or s.per.visible_enemies():
            return
        if now - getattr(s.per, "hurt_at", -99.0) < RELOAD_QUIET:
            return
        # (custom, Nov 22, the owner: "reloading as soon as they get a kill with over more than half a mag of dmr ammo";
        # "theyre reloading with ammo in the mag when people are shooting them and are on radar". Live Asylum
        # 20261122-190403: 110 of 122 DMR reloads had 8+ rounds of 15, an enemy within 25 u at all but one, half within
        # 3 s of being hit; in 31 the man came into its sights before the magazine refilled) a man known near (any sense:
        # eyes, radar, his shots heard, a callout) or a hit lately: only a nearly empty magazine (RELOAD_LOW); just after
        # a kill, half or less (RELOAD_AFTER_KILL); the top-off (RELOAD_TOP_OFF) only when it is quiet
        alive = {p.id for p in snap.players if p.alive} if snap is not None else None
        threat = now - getattr(s.per, "hurt_at", -99.0) < RELOAD_HURT_S or any(
            isinstance(k, int) and (alive is None or k in alive) and now - b.t < RELOAD_THREAT_S
            and dist(b.pos, me.pos) < RELOAD_THREAT_R for k, b in s.per.beliefs.items())
        ks = getattr(s, "kill_seen", None)
        limit = (RELOAD_LOW if threat else RELOAD_AFTER_KILL if ks is not None and now - ks[0] < RELOAD_KILL_S
                 else RELOAD_TOP_OFF)
        i = me.weapons.index(me.weapon)
        mag = me.mag[i] if i < len(me.mag) else -1
        total = me.ammo[i] if i < len(me.ammo) else -1
        if mag < 0:
            return
        top = s.__dict__.setdefault("mag_max", {})   # (learned every tick: plan)
        top[me.weapon] = max(top.get(me.weapon, 0), mag)
        if total > mag and mag <= limit * top[me.weapon] and now >= getattr(s, "reload_at", 0.0):
            act.reload, s.reload_at = True, now + 3.0
            s.notes.append("reload between fights")

    def rank(s, w):
        return RANK_GAME.get(s.game, {}).get(w, WEAPON_RANK.get(w, 1.0))

    def gun_to_drop(s, me, kind, point):
        """About to pick up a gun with both slots full: the inventory slot to hold so the swap throws away the right one
        (Halo swaps the gun in hand): an empty gun first, else the lowest ranked. None: not picking up a gun.: holding
        its BR it took the laser for its empty AR's sake, dropped the BR, then went back for the BR and dropped the
        laser, every 0.5 s for 13 s."""
        inv = [w for w in me.weapons if w not in ("none",)]
        if kind != "item" or not isinstance(point, Vec) or len(inv) < 2 or (me.pos - point).flat() > 2.0:
            return None
        if any(it["pos"] == point and it["kind"] != "weapon" for it in s.map.get("items", [])):
            return None                                   # equipment, a powerup: no gun goes
        ammo = [me.ammo[i] if i < len(me.ammo) else -1 for i in range(len(inv))]
        lying = getattr(s, "pickup_gun", None)
        new = lying[1] if lying and (lying[0] - point).flat() < 1.0 else next(
            (it["name"] for it in s.map.get("items", []) if it["pos"] == point), None)
        return s.drop_slot(inv, ammo, new)

    def choose_weapon(s, now, me, kind, arg, snap):
        """Switch to the weapon that fits. At once: the gun in hand is dry; its magazine ran out mid-fight with
        the other gun loaded (the switch beats the reload); its blast would reach us; the plasma pistol's
        overcharged bolt just left (the noob combo's precision shot). In a fight by range otherwise: the
        automatic, shotgun or sword up close, the rifle at range, with hysteresis (no switch while finishing a
        man, none sooner than 1.2 s after the last). Out of a fight the best all-rounder. Returns an inventory
        slot or -1 to keep the current one. Never while carrying the objective: a switch drops it (Reach
        Oddball: a bot dropped the ball 0.3 s after taking it)."""
        if me.has_flag:
            return -1
        if snap is not None and snap.mode == "invasion" and snap.inv_phase == 3 and me.weapon == "unknown":
            return -1      # the core in hand (it reads "unknown", before the carrier read): a switch drops it, and the held
                           # Use took it back swapping the rifle out, every tick
        inv = [w for w in me.weapons if w not in ("none",)]
        for obj in ("flag", "ball"):  # carry it in hand: Halo 2 waits for the player to select a
            if obj in inv:              # picked-up weapon (CE holds it itself); the ball scores in hand
                return inv.index(obj) if me.weapon != obj else -1
        drop = s.gun_to_drop(me, kind, arg)
        if drop is not None:
            return drop if inv[drop] != me.weapon else -1     # hold the gun the pickup will swap out
        n = len(inv)
        ammo = {i: (me.ammo[i] if i < len(me.ammo) else -1) for i in range(n)}       # -1 = not known
        mag = {i: (me.mag[i] if i < len(me.mag) else -1) for i in range(n)}
        cur = inv.index(me.weapon) if me.weapon in inv else -1
        b = s.per.beliefs.get(arg) if kind == "fight" else None
        if b is None:
            # no fight this tick (backing off, a hunt) but a man close by: the guns still go by his range, not the
            # all-rounder (live Boardwalk: three AR -> DMR swaps with a man 2-3.4 units away)
            near = min(((dist(me.pos, v.pos), k) for k, v in s.per.beliefs.items()
                        if isinstance(k, int) and now - v.t < 3.0), default=None)
            if near and near[0] < SHORT_BAND:
                arg, b = near[1], s.per.beliefs[near[1]]
        d = dist(me.pos, b.pos) if b else None
        recruit = s.p.tactics <= 0.15

        def pick(i, why):
            s.switch_ok_at = now + s.rng.uniform(1.2, 2.0)
            s.swap_why = why
            s.notes.append("switch: " + why)
            return me.weapons.index(inv[i])

        ready = [i for i in range(n) if i != cur and ammo[i] != 0 and mag[i] != 0 and inv[i] not in BLAST]
        if cur >= 0 and ammo[cur] == 0:
            # dry in hand: anything loaded. A Recruit clicks the empty gun a moment first
            s.dry_since = getattr(s, "dry_since", None) or now
            loaded = [i for i in range(n) if i != cur and ammo[i] != 0]
            if loaded and (not recruit or now - s.dry_since > s.rng.uniform(0.6, 1.2)):
                s.dry_since = None
                return pick(max(loaded, key=lambda i: s.rank(inv[i])), "dry")
        else:
            s.dry_since = None
        if cur >= 0 and d is not None and ready:
            # (custom: only to a gun that fires at him there, fight's OUT_OF_REACH hold: a Demon's DMR ran dry at 13 u,
            # it went to the assault rifle, 11 u, and held fire a second while the owner killed it; it reloads instead)
            if mag[cur] == 0 and not recruit and d < 15.0 and d <= reach(inv[ready[0]], s.game) * OUT_OF_REACH:
                return pick(ready[0], "empty magazine mid-fight")       # faster than the reload
            if me.weapon in BLAST and d < BLAST[me.weapon] + 0.5:
                return pick(ready[0], "inside its own blast")
        if cur >= 0 and me.weapon == "plasma_pistol" and 0.1 <= now - getattr(s, "combo_at", -9.0) < 1.5:
            # the bolt has left (a switch on the release tick could eat the shot): the head shot (guide 03)
            prec = [i for i in ready if inv[i] in PRECISION]
            if prec:
                s.combo_at = -9.0
                return pick(prec[0], "noob combo")
        # a sword or hammer about to reach us with no close-quarters gun out: the swap to one is not held back by the last
        # swap's wait (Cliffside Flood: the magnum was out when 41% of the Flood arrived, swapped to 1.3 s before)
        foe = snap.player(arg) if snap is not None and d is not None else None
        rushed = (foe is not None and foe.weapon in LUNGE and d < RUSH_R and me.weapon not in CQ
                  and any(inv[i] in CQ and ammo[i] != 0 for i in range(n)))
        if n < 2 or (now < getattr(s, "switch_ok_at", 0.0) and not rushed):
            return -1
        if kind != "fight" and d is None and cur >= 0 and not s.per.visible_enemies():   # (custom: a retreat too)
            # between fights (where think runs reload_check: not in a retreat either, third review B1) a gun whose
            # magazine ran out comes back out to be reloaded (reload_check reloads the gun in hand only; live CE: an
            # AR with 491 in reserve stayed empty in the pocket). Not one named like the gun in hand: a switch by
            # name cannot tell them apart (two Halo 3 "unknown"s, N8)
            empty = [i for i in range(n) if i != cur and inv[i] != me.weapon and mag[i] == 0 and ammo[i] > 0
                     and s.rank(inv[i]) >= s.rank(me.weapon)]
            if empty:
                return pick(empty[0], "reload the empty one")
        if d is not None and recruit:
            d = None       # range bands are a Regular's rule and up; a Recruit "uses the AR at Long band" (guide 01 s9)
        t = snap.player(arg) if d is not None else None
        if (t is not None and t.shield <= 0.25 and cur >= 0 and ammo[cur] != 0 and mag[cur] != 0 and me.weapon not in BLAST
                and d <= reach(me.weapon, s.game)):
            return -1      # a shot or two from the kill: finish him with what is in hand (a switch costs ~0.5 s), if it
                           # reaches him (review F1: a shotgun or sword kept at 15 units)

        def score(i):
            w = inv[i]
            if ammo[i] == 0:
                return -9.0                            # never pick an empty gun
            if d is not None and d < 15.0 and i != cur and mag[i] == 0:
                return -9.0                            # nor, mid-fight, one with its magazine out: "empty magazine
                                                       # mid-fight" swaps it straight back (live CE: every 1.5-2 s)
            v = s.rank(w)
            if w == "assault_rifle" and s.game in DMR_OVER_AR and any(
                    inv[j] == "dmr" and ammo[j] != 0 and mag[j] != 0 for j in range(n)):
                v -= 6.0                               # the loaded DMR beside it, at every range (DMR_OVER_AR)
            if d is not None:
                v += 3.0 * proficiency(w, d, s.game) - 1.0     # its range class at his distance (fully proficient +2, not -1)
                if w in LUNGE and abs(b.pos.z - me.pos.z) < 2.0:
                    # the sword or hammer out before he is in reach (a switch takes ~0.5 s) and kept until he is well
                    # away; not for a man on another floor it cannot run at. The gun the rest of the time (the player:
                    # sword users held it out at 4-15 units for 85% of their sword fights). Demon (custom): its rifle's
                    # aim wins the range fight, so the blade comes out only for the man nearly in reach (owner's
                    # Powerhouse games, Nov 7: Demons held the hammer out 216 fight ticks at a median 6 u, swung 0 times)
                    if profiles.demon_rules(s.p):
                        draw = DEMON_LUNGE_KEEP if i == cur else DEMON_LUNGE_DRAW
                    else:
                        draw = 8.0 if i == cur else 6.0
                    v += 2.5 if d < draw else 0.0
                if w in CQ:                            # up close the automatic / shotgun / sword comes out
                    v += 2.0 if d < CLOSE else 1.0 if d < SHORT_BAND else 0.0
                    if t is not None and t.weapon in LUNGE and d < RUSH_R:
                        # a sword or hammer coming for us (the Flood): the gun that stops him at arm's length is out
                        # before he gets there (Halo 4 Flood, trace 20261106-144807: 41% of the Flood that
                        # reached a survivor found him holding the magnum, swapped to it at 5.6 u)
                        v += 2.5
                elif w in PRECISION and w not in ("pistol", "magnum") and d < CLOSE:
                    v -= 1.0                           # a rifle against a man strafing at arm's length
                if (w == "plasma_pistol" and t is not None and t.shield > 0.6 and d < 10.0
                        and any(x in PRECISION for x in inv)):
                    # the noob combo's opener: strip him, then the head shot (4.0 + the in-band +2 it had before the
                    # range classes rated it 0.5). Reach's overcharge is slow: there only up close
                    v += 3.0 if s.game == "reach" else 5.5
                if t is not None and t.vehicle != -1 and w in ANTI_VEHICLE:
                    v += 4.0 if s.p.personality == "spammer" else 2.0   # a vehicle: the gun that kills it (guide 04)
                if w in BLAST:                         # its own blast: anything else (a launcher kept at point
                    v -= 6.0 if d < BLAST[w] + 0.5 else 2.0 if d < BLAST[w] + 2.0 else 0.0   # blank)
            elif not recruit:
                # between fights, the gun for the fights to come: its range classes weighted by how often each band is
                # fought (BAND_WEIGHT), so the precision rifle is in hand when the next man shows at Medium (Spire,
                # carrying a needle rifle or DMR beside an AR or repeater, bots walked between fights with the automatic
                # in hand 18% of the time, logs/tmp/heldgun.py: by rank alone the needle rifle was 0.7 better, under the
                # 1.0 a switch needs)
                v += 3.0 * sum(BAND_WEIGHT[k] * proficiency(w, game=s.game)[k] for k in range(4)) - 1.0
            if d is None and w in LUNGE and any(inv[j] not in LUNGE and ammo[j] != 0 for j in range(n)):
                # (custom, Nov 22, the owner: "Change holding sword out when enemy isnt close") nobody near: the gun, not
                # the blade (live Ivory Tower 20261122-163607: bots with a sword beside their DMR held the sword out 90%
                # of their time outside close fights, by its rank; a man at range then waited on the switch). It comes
                # out by range as before (the fight's draw within 6 u, a man within SHORT_BAND, one rushing us)
                v -= LUNGE_AWAY
            return v

        best = max(range(n), key=score)
        # Ready a loaded Reach launcher when it wins the score outside the close splash penalty.
        # The usual margin could leave it holstered for the rest of the life after one close contact.
        ready_rockets = (s.game == "reach" and not recruit and inv[best] == "rockets" and mag[best] != 0
                         and (d is None or BLAST["rockets"] + 2.0 <= d <= reach("rockets", s.game)))
        if best != cur and (cur < 0 or score(best) > score(cur) + (0.0 if ready_rockets else 1.0)):
            if s.keeps_gun(me, inv[best], t, d, cur >= 0 and ammo[cur] != 0 and mag[cur] != 0, snap):
                return -1
            return pick(best, "range" if d is not None else "best gun")
        return -1

    def keeps_gun(s, me, other, target, d, loaded, snap):
        """(custom, Nov 8) Halo 4 Demon mid-fight, the gun in hand loaded: the swap to `other` only if it kills him
        sooner counting the swap (H4_SWAP_S) and its charge (CHARGE), by brain/odds.py's kill times as he is now. Live
        Haven 1v1 20261108-185123: at 2.5 u with the owner's shield at 36% it stopped a loaded BR (0.7 s from the kill),
        took the Boltshot and held its charge 0.75 s unfired, dead; and again at 1.9 u, dead 0.4 s on (upstream's range
        score: the close-quarters lift; its "finish him" hold only at his shield 25% or under)."""
        if not s.h4_demon() or target is None or d is None or not loaded or not target.alive:
            return False
        shieldless = getattr(snap, "shieldless", False)
        keep = odds_model.kill_time(me.weapon, d, target, shieldless)
        swap = odds_model.kill_time(other, d, target, shieldless) + H4_SWAP_S + \
            (CHARGE[other][1] if other in CHARGE else 0.0)
        if keep <= swap:
            s.note(f"keep the {me.weapon}: {keep:.2f} s to the kill, the {other} {swap:.2f}")
            return True
        return False

    def threat(s, now, me, snap, k):
        """Guide 01 section 10 threat score for an enemy we see: his weapon in its band (power weapon
        100, in band 70, out of band 30), how close (melee 1.5 .. extreme 0.4), shields gone (a kill
        to take now, guide 01 catch-all rule 2: x1.15), aiming at us (1.3) or away (0.5), +40 carrying
        the objective, +30 when a teammate is already shooting him (team shot), a little for a grudge."""
        b = s.per.beliefs[k]
        e = snap.player(k)
        d = dist(me.pos, b.pos)
        base = 60.0
        if e is not None:
            lo, hi = WEAPON_RANGE.get(e.weapon, (5.0, 25.0))
            inband = lo - 1.0 <= d <= hi
            base = (100.0 if WEAPON_RANK.get(e.weapon, 1.0) >= 4.0 else 70.0) if inband else 30.0
        # The section 10 weights as they stand are a Recruit's read; the better the player, the more of what
        # decides fights it weighs (section 9: Veteran and up use the range, cover and team-shot rules in
        # full). Sim (tools/difficulty_report.py --human): no harm, any gain within the noise; the live game
        # is the test
        t = s.p.tactics
        v = base * (1.5 + 0.4 * t if d < 0.8 else 1.2 + 0.4 * t if d < 4 else 1.0 if d < 12 else 0.7 if d < 30 else 0.4)
        if e is not None:
            if e.shield <= 0.0:
                v *= 1.15
            yaw, pitch = angles_to(eye(e), me.pos + Vec(0, 0, 0.35))
            off = math.hypot(wrap(yaw - e.yaw), pitch - e.pitch)
            # aiming away: less danger to a Recruit, a free kill to a tactical player
            v *= 1.3 if off < 0.2 else (0.5 + 0.6 * t if off > 1.6 else 1.0)
            if off > 0.4 and t > 0.15 and any(
                    p.team == me.team and p.alive and p.id != me.id and dist(p.pos, e.pos) < 30
                    and abs(wrap(angles_to(eye(e), p.pos)[0] - e.yaw)) < 0.2 for p in snap.players):
                v *= 1.0 + 0.6 * t       # busy shooting a teammate: third-party him (two on one)
            if e.has_flag or k in snap.vips:     # (the enemy VIP: killing him scores, guide 07 VIP)
                v += 40.0
        if e is not None and s.team_demon() and not snap.shieldless and e.shield <= odds_model.ONE_SHOT:
            v *= ONE_SHOT_K                           # (custom, Nov 8: one shot from dead, him first)
        left = getattr(s, "spread_from", None)        # (custom: the man it just left to a teammate, SPREAD_HOLD)
        spread = s.mate_has_him(now, me, snap, e) or (left is not None and left[0] == k and now < left[1])
        if spread:
            v *= SPREAD_K
        elif getattr(s, "team_focus", {}).get(k, 0) - (1 if s.goal == ("fight", k) else 0) > 0:
            # team shot (section 10 +30, a Regular's): in full from Veteran up, a Recruit "fights whatever it sees"
            v += 60.0 * s.p.teamwork
        if k == s.last_killer:
            v += 15.0 * s.p.grudge
        if e is not None and e.vehicle != -1 and s.p.personality == "spammer" and s.anti_vehicle_gun(me):
            v += 45.0      # the Grenadier's mission, armed: the vehicle's crew before anyone on foot (vehicle_mission)
        if k == getattr(s.per, "attacker_id", None) and now - getattr(s.per, "attacker_t", -9.0) < 1.5:
            # the one shooting us right now: a tactical player turns on him; a novice stays on whoever
            # it was shooting (tunnel vision, its bad spot). the player's game: 30 of 51 bots he
            # killed were not fighting him in their last 3 s
            v += 60.0 * s.p.tactics
        if e is not None:
            v *= s.kit.threat_mod(s, now, me, e, snap)   # armor lock, decoys, sprinters, jetpacks (guide 08)
        return v

    def pick_target(s, now, me, snap, seen):
        """Highest threat; a new target must beat the current one by 25% (no flip-flopping between two
        and killing neither: guide 01 section 10). A novice tunnels: twice the threat to switch. A
        kill under way is the fastest removal (guide 01): the margin grows with the damage he has
        taken, and a target in view is held TARGET_HOLD s unless someone is at arm's length (guide 09
        4.5 and 4.8: a switch costs a re-acquire). the player's Settlement game: the threat bonuses
        swung past 25% every second in a 13-player lobby; Legendary bots switched twice as often as
        Easy ones, won 11% of their fights to Easy's 26% and their team finished last."""
        seen = [k for k in seen if not s.air_hold(now, me, snap, k)]   # (custom, Nov 24: an aircraft's crew held)
        if not seen:
            return None
        scored = {k: s.threat(now, me, snap, k) for k in seen}
        if profiles.fixed_noble(s.p):
            s.noble_focus_scores(now, me, snap, scored)   # (custom, Nov 22: joining or spreading, as it has learned)
        best = max(scored, key=scored.get)
        cur = s.goal[1] if s.goal[0] == "fight" else None
        if cur is None and profiles.demon_rules(s.p):
            cur = s.carried_target(now, snap)     # (the man it fought before a short hunt or retreat)
            if cur is not None and cur not in seen and not s.chase_ok(now, me, snap, cur):
                cur = None                        # (custom, Nov 8: Halo 4, not after him hurt or into his friends)
        if profiles.demon_rules(s.p) and cur is not None and best != cur:
            return s.demon_commit(now, me, snap, seen, scored, best, cur)
        if cur in scored and best != cur and s.shot_by_other(now, me, snap, best, cur, seen):
            return best
        if cur in scored and best != cur:
            close = dist(me.pos, s.per.beliefs[best].pos) <= 1.5
            if (now - getattr(s, "target_at", -9.0) < TARGET_HOLD or s.finishing(snap, seen)) and not close:
                return cur              # (a kill about to land goes first: it rode on the margin's jitter before)
            e = snap.player(cur)
            done = 1.0 - (e.shield + e.health) / 2.0 if e is not None else 0.0
            if scored[best] < (1.25 + 0.75 * (1.0 - s.p.tactics)) * (1.0 + 2.0 * max(0.0, done)) * scored[cur]:
                return cur
        return best

    def carried_target(s, now, snap):
        """Demon's committed opponent kept through a short hunt or retreat (custom; the owner's friend's review of his
        Powerhouse clips, Nov 7: "keep Demon's committed opponent through brief hunt and retreat transitions"): the last
        man it fought, while he lives and was seen within COMMIT_S (the fight's own reacquisition window). None
        otherwise."""
        k = getattr(s, "commit_carry", None)
        if k is None:
            return None
        e = snap.player(k)
        if e is None or not e.alive or now - s.per.last_seen.get(k, -99.0) >= COMMIT_S or k not in s.per.beliefs:
            s.commit_carry = None
            return None
        return k

    def demon_commit(s, now, me, snap, seen, scored, best, cur):
        """Demon finishes the fight it is in (the owner's Settlement 3v3v3v3, Nov 7: he won 58% of his fights and broke
        off 27%; the Demons won 34-42% and broke off 40-48%, a third of those by switching to another man and many when
        the man ducked out of sight a moment). The man it fights stays its target:
        - out of sight a moment (COMMIT_GAP s, COMMIT_HURT_GAP s when his shield is down by its reckoning): it goes after
          him (fight: the chase and corner_plan), not the next man in view;
        - in view: another man must threaten COMMIT_MARGIN x as much, more as the kill nears, and not before
          COMMIT_HOLD s.
        Either way it turns at once on the man shooting it now (shot_by_other), one at arm's length, or one aiming at it
        close in while the man it fights is not."""
        cb = s.per.beliefs.get(cur)
        tgt = snap.player(cur)
        if cb is None or tgt is None or not tgt.alive:
            return best
        e = snap.player(best)
        d_best = dist(me.pos, s.per.beliefs[best].pos)
        if s.shot_by_other(now, me, snap, best, cur, seen) or d_best <= 1.5:
            return best
        # (custom, Nov 13, the owner: "the best chance at killing anyone ... but I also want it to commit to a kill")
        # the man it fights out of sight and still waited for (demon_waiting): another man takes over only for a real
        # reason: hitting it (above), at arm's length (above), or an easier kill in view (demon_easier)
        waiting = cur not in seen and s.demon_waiting(now, snap, cur)
        if waiting:
            if e is not None and best in seen and s.demon_easier(me, e, snap.shieldless):
                s.note(f"commit: #{cur} out of sight, #{best} the easier kill")
                return best
            if s.chase_ok(now, me, snap, cur):
                s.note(f"commit: waiting for #{cur}")
                return cur
            return best
        if (e is not None and d_best < COMMIT_THREAT_R and aims_at(e, me, 0.2)
                and not (cur in seen and aims_at(tgt, me, 0.2))):
            return best                      # a man close in with us in his sights, the one we fight looking away
        if (cur in seen and best in seen and not s.finishing(snap, seen) and s.mate_has_him(now, me, snap, tgt)
                and not s.mate_has_him(now, me, snap, e) and s.noble_focus_lean(me, tgt) <= 0):
            # (custom, Nov 22: not a Noble that has learned joining wins more at this range)
            s.note(f"spread: #{cur} is a teammate's kill, on #{best}")
            s.spread_from = (cur, now + SPREAD_HOLD)
            return best                      # (custom, Nov 8: Halo 4, TEAM_TARGETS)
        est = s.per.est_shield(cur, now, snap.shieldless)
        hurt = est is not None and est <= 0.5
        if cur not in seen:
            gone = now - s.per.last_seen.get(cur, -9.0)
            # (custom, Nov 8: Halo 4, only a chase it would win, chase_ok)
            return cur if gone <= (COMMIT_HURT_GAP if hurt else COMMIT_GAP) and s.chase_ok(now, me, snap, cur) else best
        if now - getattr(s, "target_at", -9.0) < COMMIT_HOLD or s.finishing(snap, seen):
            return cur
        done = 1.0 - (tgt.shield + tgt.health) / 2.0
        return best if scored[best] >= COMMIT_MARGIN * (1.0 + 2.0 * max(0.0, done)) * scored[cur] else cur

    def demon_wait(s, now, snap, k):
        """(custom, Nov 13) How long a Demon waits for the man it fights out of sight: DEMON_WAIT_HURT s when his shield
        is down or low by its reckoning (est_shield 0.5 or less: the kill is close, he will peek again), else
        DEMON_WAIT_FULL s (a healthy man hiding is no kill to wait on)."""
        est = s.per.est_shield(k, now, snap.shieldless)
        return DEMON_WAIT_HURT if est is not None and est <= 0.5 else DEMON_WAIT_FULL

    def demon_waiting(s, now, snap, k):
        """(custom, Nov 13) Fixed Demon, the man k it fights out of sight no longer than demon_wait."""
        if not profiles.demon_rules(s.p) or k is None or k not in s.per.beliefs:
            return False
        e = snap.player(k)
        return e is not None and e.alive and now - s.per.last_seen.get(k, -9.0) <= s.demon_wait(now, snap, k)

    @staticmethod
    def demon_easier(me, e, shieldless=False):
        """(custom, Nov 13) A man in view who is an easier kill than the one a Demon waits for: his shield down (no
        shields: his body half gone), or weaker than the Demon by DEMON_EASIER and not looking its way."""
        cracked = e.health <= 0.5 if shieldless else e.shield <= 0.25
        weaker = e.shield + e.health < me.shield + me.health - DEMON_EASIER and not aims_at(e, me, 0.4)
        return cracked or weaker

    def shot_by_other(s, now, me, snap, k, cur, seen):
        """Turn on k right now, whatever the hold and the kill under way? When k is the one hitting us this second
        and the man we fight is not even aiming at us (Heroic and Legendary; a kill about to land goes first). the
        player's Construct games: of 26 first hits from someone else mid-fight, Legendary never turned in 1.5 s on
        19, and died to the man it ignored (logs/tmp/shot_case.py)."""
        if s.p.tactics < 0.5 or k != getattr(s.per, "attacker_id", None) or now - getattr(s.per, "attacker_t", -9.0) > 1.0:
            return False
        if now < getattr(s.per, "attacker_notice", 0.0):
            return False                # not noticed yet who it is (Perception.hurt_by)
        e = snap.player(cur)
        return e is not None and not aims_at(e, me) and not s.finishing(snap, seen)

    def turn_ok(s, now, me, seen, d_unseen, snap=None, k=None):
        """Turn from the man in view to one we cannot see (a radar dot, a hit from behind)? Only when he is
        much closer than the man we fight (the player closing from 3 units on a bot shooting someone 10
        off) and the fight is past its first TARGET_HOLD s, or he is shooting us and the man we fight is
        not (shot_by_other). Live, Boardwalk: Legendary turned to 97 such dots in 9 minutes, its fights
        lasted 1.2 s and it won 8% of them (Easy 29%)."""
        cur = s.goal[1] if s.goal[0] == "fight" else None
        if cur not in seen:
            return True
        if snap is not None and k is not None and s.shot_by_other(now, me, snap, k, cur, seen):
            return True
        return (dist(me.pos, s.per.beliefs[cur].pos) > 2.0 * d_unseen
                and now - getattr(s, "target_at", -9.0) >= TARGET_HOLD)

    def finishing(s, snap, seen):
        """A kill about to land: the man we fight is in view with his shield nearly gone (a DMR is two
        shots from the kill). A good player takes it before he turns to a dot on the radar."""
        cur = s.goal[1] if s.goal[0] == "fight" else None
        e = snap.player(cur) if cur in seen else None
        return e is not None and e.shield <= 0.25 and (not snap.shieldless or e.health <= 0.5)   # (no shields: hurt)

    def melee_check(s, me, snap, act):
        """A melee press goes only at an enemy in the swing (within SWING_R, SWING_DEG of the facing) with no teammate
        nearer in it. Live Beachhead Firefight Nov 6 (4 matches): presses went on after the Elite they were at died, and
        12 swung with a teammate first in the swing, 0.4-1.4 u off (GitHub #12: "melee the air and lock on the player
        after combat ... team kills")."""
        c, sn = math.cos(act.yaw), math.sin(act.yaw)

        def ahead(q):
            dx, dy = q.x - me.pos.x, q.y - me.pos.y
            d = math.hypot(dx, dy)
            return d if 1e-3 < d < SWING_R and abs(q.z - me.pos.z) < 1.5 and (dx * c + dy * sn) / d > SWING_COS else None
        foes = [d for d in (ahead(p.pos) for p in snap.players if p.alive and p.team != me.team and p.id != me.id)
                if d is not None]
        mates = [d for d in (ahead(p.pos) for p in snap.players if p.alive and p.team == me.team and p.id != me.id)
                 if d is not None]
        if not foes or (mates and min(mates) < min(foes)):
            act.melee, act.lunge_at = False, -1
            if getattr(s, "notes", None) is not None:
                s.notes.append("melee held: " + ("a teammate first in the swing" if foes else "nobody in the swing"))

    def dry_fights(s, scores, me):
        """Every gun empty and one to take: a fight is only a man at arm's length (a melee), the rest weigh 0.3. Live
        Beachhead Firefight Nov 6: a bot dry from 159 s weighed guns 6 u off at 3.0 and fought on at 3.45, nothing to
        shoot with."""
        if not (s.dry(me) and me.vehicle in (None, -1) and any(k[0] == "item" for k in scores)):
            return
        for k in [k for k in scores if k[0] == "fight"]:
            b = s.per.beliefs.get(k[1])
            if b is None or dist(me.pos, b.pos) > DRY_FIGHT_R:
                scores[k] *= 0.3

    def on_way_target(s, now, me, snap, kind, arg):
        """(Custom) Demon on foot on its way to a gun, on a hunt (ON_WAY_KINDS) or on an objective run outside Slayer
        and Race (not carrying, not its last ON_WAY_OBJ_LAST onto the point) with a man in view within
        DEMON_ENGAGE_R: the man to fight while it walks on (act: fight's aim and trigger, the walk turned toward its
        goal, as a patrol does); None otherwise, or in the last steps onto a gun (the pickup's own presses). The owner's
        Rasu game, Nov 7: a Demon looked at him 6.6 s at 22 u on its way to a plasma pistol and a gun and never fired."""
        run = kind == "objective" and snap.mode not in ("slayer", "race")   # (owner: objective runs too, Nov 7)
        # (custom, Nov 27, the owner) on its way to its Take Space spot too, until it is there (then the spot's fights)
        sp = getattr(s, "space", None)
        space = (kind == "hold" and isinstance(arg, Vec) and sp is not None and sp.get("spot") is not None
                 and sp.get("at") is None and dist(arg, sp["spot"]) < 0.5)
        if ((kind not in ON_WAY_KINDS and not run and not space) or not isinstance(arg, Vec) or not profiles.demon_rules(s.p)
                or me.vehicle not in (None, -1) or me.has_flag or s.dry(me)):
            return None
        if kind == "item" and (me.pos - arg).flat() < ON_WAY_LAST:
            return None
        if run:
            # the last steps onto it are the objective's own (a stand, a zone, the ball's pickup, staying on a loose
            # core; the flag and core takes run after any goal): fight's footwork there, not a walk to its middle
            wo = getattr(s, "walk_onto", None)
            if ((me.pos - arg).flat() < ON_WAY_OBJ_LAST or getattr(s, "stay_at", None) is not None
                    or (wo is not None and dist(arg, wo) < 1.0)):
                return None
        seen = [k for k in s.per.visible_enemies() if k in s.per.beliefs
                and dist(me.pos, s.per.beliefs[k].pos) <= DEMON_ENGAGE_R]
        return s.pick_target(now, me, snap, seen) if seen else None

    def vehicle_way_target(s, now, me, snap, seat_at):
        """(custom, Nov 15) The man to fight while on foot on the way to a vehicle's seat at seat_at: every tier, a man in
        view (pick_target), not carrying, not dry, and not in the last VEHICLE_FIGHT_LAST u, where it gets in. None
        otherwise."""
        if me.vehicle not in (None, -1) or me.has_flag or s.dry(me) or dist(me.pos, seat_at) < VEHICLE_FIGHT_LAST:
            return None
        seen = [k for k in s.per.visible_enemies() if k in s.per.beliefs]
        return s.pick_target(now, me, snap, seen) if seen else None

    def demon_objective(s, me, snap, scores, seen):
        """(custom, Nov 13, owner: "make demon bots play the objective when theyre near it") Demon within DEMON_OBJ_NEAR
        of its objective point (a defender's hill or post, a runner's flag, a mid's watch spot; not Slayer or Race, not
        carrying, on foot, not dry): a gun, a hunt, a hold or a patrol stays under the objective (DEMON_OBJ_MARGIN), and
        so does a fight until it is on the point (ON_WAY_OBJ_LAST): it walks on and fights the man in view on its way
        (on_way_target), a man at arm's length (DEMON_OBJ_ARM) still fought. Live Condemned Crazy King 20261113-204320:
        within 8 u of the hill the two Demons chose it 3% and 13% of the time (Easy to Mythic 30-85%), beaten by a gun
        grab (3.15), a stand-ground hunt (3.2) and committed fights; they stood on it 2 s and 4 s of 5 minutes."""
        if (not profiles.demon_rules(s.p) or noble.skips(s.p, "objective", getattr(s, "game", None))   # (Nov 20: Noble's tune)
                or snap.mode in ("slayer", "race") or me.has_flag
                or me.vehicle not in (None, -1) or s.order.role not in DEMON_OBJ_ROLES or s.dry(me)):
            return
        obj = [k for k in scores if k[0] == "objective" and isinstance(k[1], Vec)]
        if not obj:
            return
        key = max(obj, key=lambda k: scores[k])
        on = (me.pos - key[1]).flat() <= ON_WAY_OBJ_LAST
        if (me.pos - key[1]).flat() > DEMON_OBJ_NEAR:
            return
        if s.mate_holds(me, snap, key[1]):
            return                      # (owner, Nov 13: a teammate on it, the Demon plays as before: guards, hunts)
        cap = scores[key] - DEMON_OBJ_MARGIN
        capped = False
        for k in list(scores):
            if k[0] in ("item", "hunt", "hold", "patrol"):
                pass
            elif k[0] == "fight" and not on:
                b = s.per.beliefs.get(k[1])
                if b is not None and dist(me.pos, b.pos) < DEMON_OBJ_ARM:
                    continue
            else:
                continue
            if scores[k] > cap:
                scores[k] = cap
                capped = True
        if capped:
            s.note("objective: near it, playing it" if not on else "objective: on it, staying")

    @staticmethod
    def mate_holds(me, snap, point):
        """A living teammate on the objective (demon_objective lets go then): in King of the Hill inside the hill, else
        within ON_WAY_OBJ_LAST of the point (and about its floor, DEMON_OBJ_DZ)."""
        if snap.mode == "king" and snap.hill is not None:
            c, r = snap.hill, snap.hill_r or ON_WAY_OBJ_LAST
        else:
            c, r = point, ON_WAY_OBJ_LAST
        return any(p.alive and p.team == me.team and p.id != me.id and (p.pos - c).flat() <= r
                   and abs(p.pos.z - c.z) < DEMON_OBJ_DZ for p in snap.players)

    def carrier_shot(s, now, me, snap, kind, arg):
        """(custom, Nov 10) Halo 4 CTF, carrying the flag on foot on its way home: the man in view within
        CARRIER_SHOOT_R to shoot with the carrier's magnum while it runs on (fight's aim and trigger, the walk home as
        before, as on_way_target does); None otherwise. Live Adrift, Nov 10: bot carriers ran home 5,600 ticks with
        men listed and never fired (a carrier never got a fight goal: no other Halo gives him a gun)."""
        if (s.game != "h4" or snap.mode != "ctf" or not me.has_flag or me.vehicle not in (None, -1)
                or kind != "objective" or not isinstance(arg, Vec)):
            return None
        seen = [k for k in s.per.visible_enemies() if k in s.per.beliefs
                and dist(me.pos, s.per.beliefs[k].pos) <= CARRIER_SHOOT_R]
        return s.pick_target(now, me, snap, seen) if seen else None

    def shoot_back(s, me, snap, scores, seen, hit_recent, regroup, avoid=False):
        """(Custom) fixed Legendary and Demon on foot, shot in the last 2 s by a man it sees (his view on it): the fight
        with him over every errand (a gun, a seat, a post, a hold; SHOT_BACK_OVER), however close the gun it was sent
        for. A retreat to cover, a regroup and a hunt keep their scores. Live Forge World Nov 7: a Demon 2 u from the
        hammer it was sent for (2.95 + 0.2) walked on while the owner took its shield to 0.11 at 6 u (fight 1.76), and
        one went for a Warthog to fetch a plasma pistol (2.4) under his fire at 10 u.
        Demon also engages on sight, not shot: a man in view within DEMON_ENGAGE_R is fought over what it cannot fight on
        the way to (a seat, a hold, its Slayer post: DEMON_SIGHT_OVER); a gun and a hunt (the anti-vehicle mission's
        too) stay its goal and it fights him while it walks there (on_way_target), as the owner asked. Not when the team
        posture says avoid. The owner's Rasu game, Nov 7: with a man in view within 30 u and not hit, Demons chose an
        item 26% and a vehicle 10% of 13,187 decisions; HeadshotTV looked at him 6.6 s at 22 u (a plasma pistol for a
        vehicle 2.4, that vehicle's hunt 2.3, a gun 1.85 + 0.2 kept, over the fight's 1.87) and fired only once he was
        shot. Returns whether it lifted one."""
        if not (seen and regroup is None and not me.has_flag and me.vehicle in (None, -1) and profiles.fixed_high(s.p)):
            return False
        eyes = profiles.demon_rules(s.p) and not avoid
        if not (hit_recent or eyes):
            return False
        mission = set(getattr(s, "mission_keys", ()) or ())

        def errand(k, v, sighted):
            if sighted:
                # (a gun and a hunt go on with the fight on the way, on_way_target: only what it cannot fight on the way
                # to; the collaborator's fetch commit is a gun, so it stands)
                return k[0] in DEMON_SIGHT_OVER and (k[0] != "objective" or snap.mode == "slayer")
            if k in mission:
                return k[0] != "fight"   # (its crew in view is a fight already: threat() ranks them)
            return k[0] in SHOT_BACK_OVER
        att = getattr(s.per, "attacker_id", None)
        lifted = why = None
        for key in [k for k in scores if k[0] == "fight" and k[1] in seen]:
            e, b = snap.player(key[1]), s.per.beliefs.get(key[1])
            if e is None or b is None:
                continue
            d = dist(me.pos, b.pos)
            shot = hit_recent and d <= SHOT_BACK_R and (e.id == att or aims_at(e, me, SHOT_BACK_AIM))
            sighted = not shot and eyes and d <= DEMON_ENGAGE_R
            if not (shot or sighted):
                continue
            errands = [v for k, v in scores.items() if errand(k, v, sighted)]
            if errands and max(errands) + SHOT_BACK_MARGIN > scores[key]:
                scores[key] = max(errands) + SHOT_BACK_MARGIN
                lifted, why = True, why or ("shot at: answering him" if shot else "in sight: engaging")
        if lifted:
            s.note(why)
        return bool(lifted)

    def decide(s, now, me, snap):
        seen = s.per.visible_enemies()
        scores = {}
        s.goose_off_limits(now, me, snap)     # (custom, Nov 25: no Mongoose with an enemy on radar, veh_banned)
        s.goose_use = (now, goose_rules.self_ok(snap, me, s.order.role, None))   # (custom, Nov 27: veh_banned)
        if s.goal[0] == "fight" and isinstance(s.goal[1], int):
            s.commit_carry = s.goal[1]          # the man it fights, carried through a hunt or a retreat (carried_target)
        post = getattr(s, "posture", 0.5)     # the team's score posture (director, brain/match.py)
        post = s.kit.posture(now, me, post)   # its own overshield: aggressive while it lasts (EQ-OS-02)
        friends = sum(1 for p in snap.players if p.team == me.team and p.alive and p.id != me.id
                      and dist(p.pos, me.pos) < 12)
        # (custom: perception's hurt_at too, every tick: hit_at is only set inside fight, so a bot shot on its way to a
        # gun or a seat read "not hit" and its under-fire exceptions never held; live Forge World Nov 7, two Demons
        # walked to a hammer and a Warthog while the owner broke their shields)
        hit_recent = now - max(getattr(s, "hit_at", -9.0), getattr(s.per, "hurt_at", -9.0)) < 2.0
        avoid = False
        t = s.pick_target(now, me, snap, seen) if seen and not me.has_flag else None
        if t is not None:                     # (custom, Nov 24: None when all in view are an aircraft's held crew)
            # an enemy in view outranks the director's orders (objective tops out at 1.4): a
            # human shoots the man in front of him. Before this fights lost to orders and lasted
            # 0.84 s median, 956 of 965 ending with the target alive (H2A Zenith)
            scores[("fight", t)] = 1.5 + 0.4 * s.p.aggression
            if s.order.role == "runner" and dist(me.pos, s.per.beliefs[t].pos) > 12:
                scores[("fight", t)] -= 1.2 * s.p.objective   # runners skip far fights
            if me.id in snap.vips and dist(me.pos, s.per.beliefs[t].pos) > 8:
                scores[("fight", t)] -= 0.6 * s.p.objective   # the VIP holds back from fights (guide 07 VIP)
            # enemy about to win, or a lead to protect: fight only two-on-one, or when he is on us
            # (guide 01 section 12: "fight only two-on-one, never cross open lanes")
            avoid = (post <= 0.3 and len(seen) > friends and not hit_recent
                     and dist(me.pos, s.per.beliefs[t].pos) > 8)
            e, dt_ = snap.player(t), dist(me.pos, s.per.beliefs[t].pos)
            lo, hi = WEAPON_RANGE.get(e.weapon if e else "", (5.0, 25.0))
            if (e is not None and s.p.tactics >= 0.75 and not hit_recent and friends == 0 and e.shield > 0.5 and dt_ > 6
                    and WEAPON_RANK.get(e.weapon, 1.0) >= 4.0 > WEAPON_RANK.get(me.weapon, 1.0) and lo - 1.0 <= dt_ <= hi):
                # his power weapon in its band, none of ours, nobody with us: no fight, break line of sight and
                # regroup (guide 01 section 10, engagement rule 5; Veteran and up, section 9). Only into cover
                # right there: turning to run in the open from a sniper or rockets is a shot in the back
                cover = s.cover_from(me, [s.per.beliefs[t].pos])
                if cover is not None and dist(me.pos, cover) <= COVER_NEAR * 0.5:
                    scores[("fight", t)] = 0.3
                    scores[("retreat", cover)] = 2.0
            if avoid:
                scores[("fight", t)] = 0.3
        if s.goal[0] == "fight" and not me.has_flag and not avoid:
            # finish the fight: the same target until it dies or has been out of sight COMMIT_S (longer
            # with its shield down), chasing where it was (fight: aim there, close in). Objectives and
            # items no longer pull a bot out of a live fight: 60% of Lockdown fights ended that way with
            # the target alive (tools/fight_ends.py)
            tgt = snap.player(s.goal[1])
            gone = now - s.per.last_seen.get(s.goal[1], -9.0)
            weak = tgt is not None and tgt.shield <= 0.05 and (not snap.shieldless or tgt.health <= 0.5)
            # (custom, Nov 8: Halo 4 Demon, a man out of sight only by chase_ok: healthy, winning, no friends of his by)
            chase = s.goal[1] in seen or s.chase_ok(now, me, snap, s.goal[1]) or s.noble_flicker(now, s.goal[1])
            if tgt and tgt.alive and gone < (COMMIT_WEAK_S if weak else COMMIT_S) and chase:
                # the commitment is to fighting, not to one man: when the threat ranking (pick_target,
                # 25% stickiness built in) picked someone else in view, the commitment goes with it
                # (the committed score pinned bots on their target while the player killed them)
                keep = s.goal if not seen or me.has_flag or t is None or t == s.goal[1] else ("fight", t)
                scores[keep] = max(scores.get(keep, 0.0), 2.6 + 0.3 * s.p.aggression)
        # (custom, Nov 8: not at an aircraft's controls: from the air the men under it are tracker dots all the time, and
        # the hunt this rule scores, 3.2 for Demon, beat the fight, 1.78, mid-dive: live Blood Crash 20261108-152614, a
        # Demon pilot's runs ended in a "path" to the dot 4 times in its first 30 s. A pilot has no corner to check)
        if s.p.aware > 0.5 and not me.has_flag and not s.piloting(me, snap):   # Heroic and Legendary (a Regular tunnels)
            # a radar dot or a hit from a man not seen yet, close by: an aware player checks it even
            # mid-fight (the player's Reach game: bots shot someone 10 units off while the player closed in
            # from 3 units on their radar); a cracked target in view is finished first. A novice tunnels
            cur = s.goal[1] if s.goal[0] == "fight" else None
            # Demon (custom): a man on its tracker out to DEMON_RADAR_TURN_R is checked too, its shield holding (the
            # owner's Powerhouse games, Nov 7: of 21 Demons he killed, 11 knew him by a dot under 1 s old through their
            # last 3 s and 6 of those never turned on him: an item, a retreat, another man). Cracked: arm's length only
            radius = 3.5
            if profiles.demon_rules(s.p) and (snap.shieldless or me.shield >= 0.5):
                radius = DEMON_RADAR_TURN_R
            near = [(dist(me.pos, b.pos), k) for k, b in s.per.beliefs.items() if isinstance(k, int) and not b.seen
                    and b.source in ("radar", "hit") and now - b.t < 1.0 and k != cur and dist(me.pos, b.pos) < radius]
            # (custom, Nov 13) a Demon waiting for the man it fights out of sight (demon_waiting): a dot only by the
            # usual rule, much nearer than him or shooting it (turn_ok let any dot win once he was out of view)
            waiting = s.demon_waiting(now, snap, cur) and cur not in seen
            if (near and waiting and not s.shot_by_other(now, me, snap, min(near)[1], cur, seen)
                    and dist(me.pos, s.per.beliefs[cur].pos) <= 2.0 * min(near)[0]):
                near = []
            if near and not s.finishing(snap, seen) and s.turn_ok(now, me, seen, min(near)[0], snap, min(near)[1]):
                # a hunt (look_point watches the corner he would come round). As a "fight" on a man never seen it
                # aimed at the dot through the wall, and the next decision skipped that dot (the target in hand), went
                # for an item, then fought the dot again: every 0.13 s, never firing while the player shot it
                scores[("hunt", s.per.beliefs[min(near)[1]].pos)] = 2.7 + 0.5 * s.p.aware
        # back off to recharge only when losing the trade: cracked and outnumbered, or the
        # enemy is healthier. Otherwise commit (a human finishes a fight he is winning). How cracked
        # is cracked follows the posture: careful near the enemy's win, stubborn when all-in.
        thr = max(0.05, min(0.45, 0.25 + 0.5 * (0.5 - post)))
        # (a match without shields, Team SWAT: every shield reads 0, so cracked is the body at half)
        cracked = me.health < 0.5 if snap.shieldless else me.shield < thr and me.health < 0.8
        threats = [s.per.beliefs[k].pos for k in seen]
        reach = COVER_NEAR * (0.5 + 0.5 * s.p.tactics)  # how far a bot will go for cover (top: 6 units)
        if cracked and seen and s.p.tactics > 0.15:      # novices fight it out wherever they stand
            mine = me.shield + me.health
            theirs = max(((snap.player(k).shield + snap.player(k).health) for k in seen if snap.player(k)), default=0.0)
            if len(seen) > 1 or theirs > mine + 0.3:
                # losing: break line of sight, but only to cover that is right there
                cover = s.cover_from(me, threats)
                # ... cover reached before the damage coming in kills us (run 2.25 u/s); else fight it out
                taking = sum(x for t, x in getattr(s.per, "losses", []) if now - t < 1.5) / 1.5
                if cover is not None and dist(me.pos, cover) <= reach and dist(me.pos, cover) / 2.25 < 0.6 * mine / max(taking, 1e-3):
                    scores[("retreat", cover)] = 2.5 + 0.5 * s.p.tactics + 0.3 * s.p.caution
                    s.recharge_until = now + 7.0  # guide 06: a popped shield is 7-10 s out of the fight
        moved = s.relocate_point(now, me, snap)
        if moved is not None:
            scores[("retreat", moved)] = 2.4
        regroup = s.regroup_point(now, me, snap, seen, post)
        if regroup is not None:
            scores[("retreat", regroup)] = 3.0     # over the committed fight (2.6 + 0.3 aggression)
        recent = [b.pos for k, b in s.per.beliefs.items() if isinstance(k, int) and now - b.t < 10.0]
        # untouched for SHIELD_BACK the shield is full in every Halo, whatever it reads: no recharge retreat past that
        # (Reach read 0 shields all match on and Heroic / Legendary bots hid at cover for minutes)
        recharged = now - getattr(s.per, "hurt_at", -99.0) > SHIELD_BACK
        if (not seen and not me.has_flag and me.shield < 0.5 and s.p.tactics > 0.15 and recent
                and s.goal[0] != "fight" and not recharged and not snap.shieldless):     # (no shield to recharge)
            # a fight is over and the shield is down: recharge behind cover near here before the next
            # one, rather than walk on cracked (a novice does; that is its bad spot)
            cover = s.cover_from(me, recent)
            if cover is not None and dist(me.pos, cover) <= reach + 2.0:
                scores[("retreat", cover)] = max(scores.get(("retreat", cover), 0.0), 1.6 + 0.6 * s.p.tactics)
                s.recharge_until = now + 7.0
        mend = s.mend_point(now, me, snap, seen)
        if mend is not None:
            scores[("retreat", mend)] = max(scores.get(("retreat", mend), 0.0), MEND_SCORE)
        outgunned = s.sidearm_cover(me, snap, seen)
        if outgunned is not None:
            scores[("retreat", outgunned)] = max(scores.get(("retreat", outgunned), 0.0), DEMON_SIDEARM_SCORE)
        if avoid:
            away = s.cover_from(me, threats) or s.away_from(me, threats)
            scores[("retreat", away)] = 1.0
        # retreated: stay out until the shield is back (re-peeking at half shield loses: guide 01
        # section 11), unless someone walks right into us
        close = any(dist(me.pos, s.per.beliefs[k].pos) < 5 for k in seen)
        if (now < getattr(s, "recharge_until", 0.0) and me.shield < 0.95 and not recharged and not close
                and s.goal[0] == "retreat" and not snap.shieldless):
            scores[s.goal] = max(scores.get(s.goal, 0.0), 2.3)
        o = s.order
        if o.role in ("runner", "escort", "defender", "hunter", "cutoff", "mid", "screen") and o.point:
            live = s.live_point(me, snap)
            pt = live or s.objective_point(me)
            scores[("objective", pt)] = 0.5 + 0.7 * s.p.objective
            if o.role == "runner" and dist(me.pos, o.point) < 10:
                # at the stand: grab it, unless a defender is right there (clear the room first;
                # a CE carrier cannot shoot back)
                guarded = any(dist(s.per.beliefs[k].pos, o.point) < 12 for k in seen)
                scores[("objective", pt)] += 0.0 if guarded else 1.0
                if snap.mode == "ctf" and s.grab_ok(me, snap, o.point, seen):
                    # inside GRAB_R the grab, unguarded or with company: it beats a new fight, not a committed one
                    scores[("objective", pt)] = max(scores[("objective", pt)], GRAB_SCORE)
            carried = (snap.skulls_held or {}).get(me.id, 0) if snap.mode == "headhunter" else 0
            if (o.role == "runner" and carried > 0 and not me.has_flag
                    and any(dist(o.point, z) < 1.0 for z, r, _ in (snap.obj_zones or ()))):
                # (custom, Nov 12) a banker (director.hh_bankers) carrying skulls to a drop point: like a flag carrier,
                # more so the more he carries. Before, 0.7-1.7 lost to a hunt's 3.16: live Launch Station Headhunter
                # 20261112-223426, a bot with 13-16 skulls hunted round the live drop point 20 s and died with them
                scores[("objective", pt)] = max(scores[("objective", pt)],
                                                HH_BANK_SCORE + HH_BANK_PER * min(carried, HH_BANK_CAP))
            if me.has_flag:
                scores[("objective", pt)] = 3.0  # carrying: go home, do not stop to fight
            elif (o.role == "hunter" and live is not None) or o.role == "cutoff":
                # our flag is out: get it back (its carrier, or stand on it the 15 s Reach's return takes); a cut-off
                # (custom) gets to its point on his way home first, as much the job
                scores[("objective", pt)] = 1.3 + 0.6 * s.p.teamwork
            elif getattr(s, "blitz_until", 0.0) > now:
                # the team's blitz (director.blitz_tick): its rally, then the objective, ahead of side trips
                scores[("objective", pt)] = max(scores[("objective", pt)], 1.3 + 0.6 * s.p.teamwork)
        unseen = {k: b for k, b in s.per.beliefs.items() if not (isinstance(k, int) and b.seen)}
        if o.role == "cutoff":
            # (custom) a cut-off waits on his way home: hunting his emblem was the walk back after him (live Adrift)
            unseen = {k: b for k, b in unseen.items() if b.source != "marker"}
        known = list(unseen.values())
        if known and not me.has_flag:
            rank = lambda k: unseen[k].t + (3.0 if unseen[k].weak else 0.0)
            hk = max(unseen, key=rank)
            # the man we hunt stays the one we hunt while what we know of him is nearly as fresh as the newest: the
            # newest radar dot flipped between two men 92 times a minute of Legendary hunting and the bots milled about
            # between them
            cur = getattr(s, "hunt_key", None)
            if s.goal[0] == "hunt" and cur in unseen and rank(cur) >= rank(hk) - HUNT_KEEP:
                hk = cur
            s.hunt_key, b = hk, unseen[hk]
            # a called-out cracked enemy is a free kill: humans push it. Behind: hunt harder; ahead or the
            # enemy about to win: let them come (score posture). A chase into the unknown loses to whoever
            # else is there (guide 07 Team Slayer: "never by a solo chase"; FFA, and so any lobby of three
            # teams or more: never start a fight, the third party wins it): a tactical player hunts a weak
            # man, or with a mate against one team; otherwise it holds and lets them come (the player's
            # Settlement game, four teams: 82% of Legendary deaths came mid-hunt, Easy's 16%)
            crowd = len({p.team for p in snap.players if p.team != me.team}) >= 2
            # (custom, Nov 25, the owner on FFA's "never start a fight": "Remove that entirely") three teams or more,
            # no caution: it hunts as in a team game with a mate (Sweeepin, a Noble, live Launch Station FFA
            # 20261124-221103: 13% of its time in fights, 4 kills in 237 s alive)
            cautious = 1.0 - 0.6 * s.p.tactics if friends == 0 and not crowd and not b.weak else 1.0
            want = (0.3 + 0.6 * s.p.aggression + (0.35 if b.weak else 0.0)) * (0.4 + 1.2 * post) * cautious
            if me.weapon in SNIPERS and s.p.tactics > 0.15 and dist(me.pos, b.pos) < 25.0:
                # gun sense: a sniper holds its lane and lets him show, it does not walk round the corner into him
                want *= 0.4
            if snap.mode == "infection" and s.order.role == "defender":
                want *= 0.2      # Infection: a survivor in its hold, an infected at its corner: let him come (issue #3)
            # (Demon: where he got to since, anticipate.predict; the others go to where he was)
            hunt_at = s.guess(now, me, hk, b) if isinstance(hk, int) else b.pos
            scores[("hunt", hunt_at)] = max(scores.get(("hunt", hunt_at), 0.0), want)   # (never under the close-dot check's)
            hit = [b for b in known if b.source == "hit" and now - b.t < 2.0]
            if hit:   # being shot by someone we have not seen: turn and find him (everyone does)
                scores[("hunt", hit[-1].pos)] = max(scores.get(("hunt", hit[-1].pos), 0.0), 1.4 + 0.4 * s.p.aggression)
            att = getattr(s.per, "attacker_id", None)
            # (not before it notices who it is, its reaction time off to the side: turning at once, Legendary answered a
            # shot in 0.20 s to the player's 0.40, live Spire; the mid-fight turn, shot_by_other, waited already)
            if (att is not None and now - getattr(s.per, "attacker_t", -9.0) < 1.0 and s.p.tactics > 0.15
                    and now >= getattr(s.per, "attacker_notice", 0.0)
                    and att not in seen and (s.goal[0] != "fight" or s.goal[1] != att) and att in s.per.beliefs
                    and not s.finishing(snap, seen)
                    and s.turn_ok(now, me, seen, dist(me.pos, s.per.beliefs[att].pos), snap, att)):
                # shot from behind while fighting someone else: a tactical player turns to find him
                # (it beats the committed fight); a novice keeps shooting the man in front
                scores[("hunt", s.per.beliefs[att].pos)] = 2.7 + 0.5 * s.p.tactics
        # Easy knows no power spots; a camper with an objective job works that, not the team's nearest hold: on every
        # CTF map checked the first hold IS the flag stand, so camper defenders scored it 0.74 over their cover post
        # 0.71 and crouched on the flag
        if (s.p.camping > 0.5 and s.p.map_iq > 0.15 and not me.has_flag
                and s.order.role not in ("runner", "escort", "defender", "hunter", "cutoff")):
            spot = min(s.map["holds"][s.team], key=lambda h: dist(h, me.pos))
            scores[("hold", spot)] = 0.2 + 0.6 * s.p.camping
        if not me.has_flag and getattr(s, "can_pickup", True):   # H2A / H4: pickups not decoded: no trips
            it = s.best_item(now, me)
            if it:
                scores[("item", it[0])] = it[1]
            rearm = s.rearm_point(me, snap)
            if rearm is not None:     # out of ammo: nothing matters more than a loaded gun
                # (custom, Nov 9: Halo 4, every gun empty or every gun but a sidearm: MAIN_DRY_SCORE)
                if s.game == "h4" and (s.dry(me) or s.main_dry(me)):
                    scores[("item", rearm)] = MAIN_DRY_SCORE
                else:
                    scores[("item", rearm)] = 3.0 if s.dry(me) else 0.9
            up = s.upgrade_point(me, snap, reach=UPGRADE_R)
            # a better gun lying close (a dead man's sniper): a player takes it unless a man is on him
            close_foe = any(k in s.per.beliefs and dist(me.pos, s.per.beliefs[k].pos) < 12.0 for k in seen)
            if up is not None and not close_foe and not hit_recent:
                # (on its way, a step or two: over the walk back to its post, 1.2 + 0.6 at most; keep_role lets it be)
                scores[("item", up)] = max(scores.get(("item", up), 0.0),
                                           1.9 if dist(me.pos, up) < UPGRADE_ON_WAY else 1.2 + 0.4 * s.p.map_iq)
            fetch = getattr(s, "fetch", None)
            if fetch is not None and now < fetch[2]:
                # the team's run for a power weapon lying loose (director.power_runs): this bot is the one sent, its
                # post does not hold it back (keep_role; 1.85 is over the way back to a post, 1.2 + 0.6 at most, under a
                # fight it is in, 1.5 + 0.4 aggression + 0.2 kept) (not over a man in sight within 15 u or one hurting
                # us: a fetcher who walked past fights lost Normal a third of its kills in the sim once runs went to
                # every mode isoR / isoP)
                busy = hit_recent or any(dist(me.pos, s.per.beliefs[k].pos) < 15.0 for k in seen)
                want = 1.2 if busy else 1.85
                if (profiles.demon_rules(s.p) and (me.pos - fetch[0]).flat() < FETCH_COMMIT_R
                        and abs(me.pos.z - fetch[0].z) < FETCH_COMMIT_DZ):
                    # Demon a few steps from the gun: take it, then fight with it (live Headlong: 107 of 253 runs left
                    # for a fight, 57 for a hunt; 25 of 282 got the gun). A man close in is still fought first (decide's
                    # close-fight rule, CLOSE_FIGHT_R), and the one shooting it from out of view still turns it (3.15+)
                    want = FETCH_COMMIT_SCORE
                scores[("item", fetch[0])] = max(scores.get(("item", fetch[0]), 0.0), want)
            # urgency: while a man runs with our flag or the core, a gun lying about waits unless ours are dry or it is
            # right by us (one theft drew 66 gun choices from its 6 defenders in 10 s, Boardwalk)
            if s.theft(me, snap) and not s.dry(me):
                for k in [k for k in scores if k[0] == "item" and dist(me.pos, k[1]) > 3.0]:
                    scores[k] *= 0.25
        s.vehicle_mission(now, me, snap, scores)
        s.keep_role(scores, me, snap, seen)
        s.break_stalemates(now, me, snap, scores)
        s.stand_ground(now, me, snap, scores)
        s.demon_odds_rules(now, me, snap, scores, seen)     # (custom: Halo 4 Demon, Reach Demon / Mythic: a break wins)
        if snap.mode == "race":
            # Race scores laps, not kills (RACE-01): the gate first; far fights, hunts and guns lying about only on the
            # way (a man close in is still fought, below). Live Rat Race: bots chose fights in 50-90% of their
            # decisions and the objective in 1-25%, 4 gates taken by 16 players in 44 s
            for k in scores:
                if k[0] in ("fight", "hunt", "item", "hold"):
                    scores[k] *= 0.3
        shot_back = s.shoot_back(me, snap, scores, seen, hit_recent, regroup, avoid)
        if not me.has_flag and scores:
            # a man in sight within CLOSE_FIGHT_R is fought whatever the post (live Spire Invasion: an attacker and a
            # defender walked 14 s side by side at 0.4 u to the same territory, each scoring its post 2.0 / 1.8 over
            # the other 1.7 / 1.6, neither shooting; 37% of the match's decisions with a man in sight under 8 u chose
            # the post). Shields down, backing off to cover still wins past arm's length (a CTF runner at their flag
            # grabs it first: only a man at arm's length is fought there, GRAB_R)
            theirs = (snap.flags or {}).get(1 - me.team % 2) if snap.mode == "ctf" and s.order.role == "runner" else None
            grab = theirs is not None and theirs.state != "carried" and s.grab_ok(me, snap, theirs.pos, seen)
            for key in [k for k in scores if k[0] == "fight" and k[1] in seen]:
                b = s.per.beliefs.get(key[1])
                d = dist(me.pos, b.pos) if b is not None else 99.0
                if d < (3.0 if grab else CLOSE_FIGHT_R) and regroup is None:   # (alone against two: regroup_point)
                    top = max(v for k, v in scores.items() if k[0] != "retreat" or d < 3.0)
                    scores[key] = max(scores[key], top + 0.25)
        s.demon_objective(me, snap, scores, seen)
        infected = False
        if snap.mode == "infection":
            from .modes import zombie_team
            infected = zombie_team(snap) == me.team
            if infected:
                # the infected take no guns, seats or rests: they hunt (Nov 4: Halo 3's zombies were not
                # aggressive enough; a Deadlock playtest: their decisions went to items 49%, retreats 6%, vehicles 4%,
                # where Halo 4's Flood, with pickups off there, hunted; 1.0 conversions a zombie-minute to 1.5-2.5)
                for k in [k for k in scores if k[0] in ("item", "vehicle", "retreat", "hold")]:
                    del scores[k]
        patrol = getattr(s, "infantry_patrol", None)
        if (patrol is not None and now < patrol[1] and snap.mode != "invasion" and not infected
                and me.vehicle in (None, -1) and not me.has_flag and (seen or not hit_recent)
                and all(dist(me.pos, s.per.beliefs[k].pos) >= 18.0 for k in seen)
                and not any(kind == "retreat" for kind, _ in scores)
                and dist(me.pos, patrol[0]) >= 4.0):
            scores[("patrol", patrol[0])] = 1.25
        s.board_check(me, snap, scores)
        s.stay_on(scores, me, snap, seen)
        bans = getattr(s, "goal_ban", {})
        grab = getattr(s, "grab_point", None)
        for k in [k for k in scores if k[0] in ("objective", "item", "hunt", "hold", "patrol")
                  and bans.get(s._goal_key(k), 0) > now]:
            if k[0] == "objective" and grab is not None and dist(k[1], grab) < 1.0:
                continue                    # an objective to pick up is never given up (headway; Spire, live)
            if s.runner_objective(k):
                continue                    # (custom, Nov 23) nor a runner's: it reroutes (reroute)
            del scores[k]                   # gave up on it lately: it could not be reached
            if k[0] == "objective" and s.order.point is not None:
                # another spot by the objective, not a roam
                alt = s.alt_post(now, k[1], bans)
                if alt is not None:
                    scores[("objective", alt)] = 0.5 + 0.7 * s.p.objective
        if seen and patrol is not None and ("patrol", patrol[0]) in scores:
            # A distant spawn sighting can wait while a patroller crosses to the side lane.
            for key in scores:
                if key[0] == "fight":
                    scores[key] *= 0.30
        s.demon_recharge(now, me, snap, scores, seen)   # (custom, Nov 17: Demon, out of sight: cover until its shield is full)
        s.demon_no_new_fight(now, me, snap, scores, seen)   # (custom, Nov 18: Demon, hurt: no new fight, cover first)
        s.demon_break_second(now, me, snap, scores, seen)   # (custom, Nov 18: Demon, a second man on it: out of his sight)
        s.peek_timing(now, me, snap, scores, seen)          # (custom, Nov 18: Reach Demon / Mythic: go as he looks away)
        s.noble_push(me, snap, scores, seen)                # (custom, Nov 20: Noble: the man in view first)
        s.noble_spot(now, me, snap, scores, seen)           # (custom, Nov 20: Noble: a winning spot, not a walk at him)
        s.take_space(now, me, snap, scores, seen)           # (custom, Nov 22: Demon / Noble: Take Space after a kill;
        #                                                     Nov 24: Flankers and Rushers but Easy, all match)
        s.flag_fight_scores(now, me, snap, scores)      # (custom, Nov 17: Reach carrier dying anyway: drop it and fight)
        s.power_commit(now, me, snap, scores, hit_recent)   # (custom, Nov 18: a power weapon run is finished)
        # what the bot weighed and why (tools/observer.py): the scores and the facts behind them
        mv = next((x for x in snap.vehicles if x["handle"] == me.vehicle), None) if me.vehicle not in (None, -1) else None
        if (mv is not None and getattr(s, "seat", None) == "driver"
                and (vehicles.spec(mv["kind"]) or {}).get("move") == "air"):
            # a pilot does not fly off for a gun it cannot take from the seat or away from the man it should hunt: live
            # (Shrine 20261104-154714, bot 9's Banshee) item and retreat were 1221 of its 2852 choices, the fight 331
            for k in [k for k in scores if k[0] in ("item", "retreat")]:
                del scores[k]
        s.dry_fights(scores, me)
        s.plant_hold(now, me, snap, scores)     # (custom, Nov 18: the bomb within PLANT_HOLD_R of its goal: the plant only)
        s.air_hold_scores(now, me, snap, scores)   # (custom, Nov 24: no fight on an aircraft's held crew)
        s.last_scores = scores
        s.last_flags = dict(post=round(post, 2), seen=len(seen), friends=friends, avoid=avoid, cracked=cracked,
                            recharge=now < getattr(s, "recharge_until", 0.0), hit=hit_recent)
        if not scores:
            if s.order.role not in ("ride", "board", "drive"):
                return ("roam", None)
            # (custom, Nov 8) nothing else scored is no reason to drop the team's call to a vehicle (below): a Legendary
            # sent to Redoubt's Wraith 1 s after its spawn roamed the other way 7.5 s with nothing scored, and turned
            # for it only when a hunt came up (20261108-010650, 10.8-18.5 s)
            scores[("roam", None)] = 0.0
        if s.goal in scores and s.goal[0] != "hold":
            scores[s.goal] += 0.2           # humans commit: no flip-flopping between two close goals
                                            # (a camper still gets restless now and then)
        best = max(scores, key=lambda k: scores[k] + s.rng.uniform(0, 0.15))
        # the director called it onto a gun or a seat (a honk): it goes unless the fight is close. Any fight used to
        # win: live, Boneyard, two bots called to a Warthog's gun traded shots 25 u away and never got there
        close_fight = best[0] == "fight" and best[1] in s.per.beliefs and dist(me.pos, s.per.beliefs[best[1]].pos) < 8.0
        # (custom, Nov 19) not on its way to drive the team's aircraft (director.crew_orders): a shot at it from afar
        # does not stop that walk, only a fight within 8 u. In tools/banshee_sim.py's Boneyard games the Banshee went
        # unflown in 3 of 5 matches: its drivers came to 7-10 u under the pad, turned for the long way up through the
        # middle, were shot at, fought there and died
        air_job = s.order.role == "drive" and any(
            v["handle"] == s.order.target and (vehicles.spec(v["kind"]) or {}).get("move") == "air" for v in snap.vehicles)
        close_fight = close_fight or (shot_back and best[0] == "fight" and not air_job)     # (custom: shoot_back)
        # (the core at stake: on foot, by the lift and the drops; on a loose objective: no seat, no ride, stay_on)
        urgent = s.urgent(me, snap) or getattr(s, "stay_at", None) is not None
        if s.order.role in ("ride", "board", "drive") and not close_fight and not urgent:
            # (drive: the team's pick for a role, director.crew_orders, from up to its CREW_REACH)
            v = next((v for v in snap.vehicles if v["handle"] == s.order.target), None)
            if v is not None and dist(me.pos, Vec(*v["pos"])) < (50 if s.order.role == "drive" else 30) \
                    and vehicles.usable(v, now, s.duds()) and not s.veh_banned(v, now) \
                    and (s.order.role != "drive" or (s.may_drive(v, snap) and not s.wheel_yield(v))) \
                    and (s.order.role == "drive" or s.seat_ok(v, s.order.role, me.has_flag)):
                s.vehicle_until = max(getattr(s, "vehicle_until", 0.0), now + 4.0)
                return ("vehicle", v["handle"])
        if s.goal[0] == "vehicle" and best[0] != "fight" and not urgent:
            v = next((v for v in snap.vehicles if v["handle"] == s.goal[1]), None)
            if (v and (not v["occupied"] or s.order.role in ("ride", "board")
                       or (s.order.role == "drive" and s.order.target == v["handle"] and v.get("team") == me.team
                           and vehicles.wheel_open(v, snap)))
                    and now < getattr(s, "vehicle_until", 0.0)
                    and vehicles.usable(v, now, s.duds()) and not s.veh_banned(v, now)
                    and (s.order.role in ("ride", "board") or (s.may_drive(v, snap) and not s.wheel_yield(v)))
                    and (s.order.role not in ("ride", "board") or s.seat_ok(v, s.order.role, me.has_flag))):
                return s.goal                  # committed to this vehicle run
            if now >= getattr(s, "vehicle_until", 0.0):
                s.vehicle_retry_at = now + 20.0   # could not get in: walk for a while
        far = best[1] if isinstance(best[1], Vec) else None
        errand = getattr(s, "errand", None)
        if errand is not None and not close_fight:
            # spawned at River in phases 2-3 for the free Warthog or Falcon by it: straight to it, then on to the fight
            v = next((v for v in snap.vehicles if v["handle"] == errand[0]), None)
            if (now < errand[1] and v is not None and not v["occupied"] and me.vehicle in (None, -1) and not urgent
                    and vehicles.usable(v, now, s.duds())
                    and not me.has_flag and not s.veh_banned(v, now) and s.may_drive(v, snap) and not s.wheel_yield(v)):
                s.drive_to = far or s.objective_point(me)
                s.vehicle_until = max(getattr(s, "vehicle_until", 0.0), now + 4.0)
                return ("vehicle", v["handle"])
            s.errand = None
        # (a race is a whole lap of gates 15-50 u apart: every racer rides, RACE-01)
        # (not for a gate 12 u off: out of its Ghost under a gate on a ledge, a racer walks up, it does not get back in)
        trip = dist(me.pos, far) if far else 0.0
        trip = 40.0 if snap.mode == "race" and (trip > 12.0 or s.game == "reach") else trip   # (Reach: riding only counts)
        # (Firefight teammates stay on foot with the person; a ride to his gun is its own order: live Beachhead Nov 6,
        # 596 rows off to a Mongoose for a hunt 35.5 u away, and driving, they went into walls, GitHub #12)
        ff_mate = snap.mode == "firefight" and s.order.role in ("escort", "defender")
        if (profiles.wheelman(s.p) and me.vehicle in (None, -1) and not me.has_flag and not close_fight and not urgent
                and not infected and not ff_mate and snap.mode != "race" and now >= getattr(s, "vehicle_retry_at", 0.0)):
            pick = s.wheel_pick(now, me, snap)
            if pick is not None:
                s.drive_to = far or s.patrol_point(me)
                s.vehicle_until = max(getattr(s, "vehicle_until", 0.0), now + 4.0)
                return ("vehicle", pick["handle"])
        # (custom, Nov 29, the owner: a KD Warrior "go for the scorpion") a free Scorpion within WHEEL_SEEK_R, its sniper
        # run first (fetch)
        if (profiles.kd_warrior(s.p) and me.vehicle in (None, -1) and not me.has_flag and not close_fight and not urgent
                and not infected and not ff_mate and snap.mode != "race" and getattr(s, "fetch", None) is None
                and now >= getattr(s, "vehicle_retry_at", 0.0)):
            pick = s.kd_pick(now, me, snap)
            if pick is not None:
                s.drive_to = far or s.patrol_point(me)
                s.vehicle_until = max(getattr(s, "vehicle_until", 0.0), now + 4.0)
                return ("vehicle", pick["handle"])
        if (far and trip > VEHICLE_TRIP and not me.has_flag and best[0] not in ("fight", "patrol") and not urgent and not infected
                and not ff_mate and now >= getattr(s, "vehicle_retry_at", 0.0)):
            # any vehicle the table knows (brain/vehicles.py), by its value, nearness and the trip's length
            # (not on wheels to a goal far over it: live Spire 20261105-060020 phase 3, five attackers took turns in
            # the Warthog at the spire's foot for the core 37 u up, 300-1,200 rows each "waiting for crew", no pickup)
            pick = max((v for v in snap.vehicles if vehicles.usable(v, now, s.duds()) and not s.veh_banned(v, now)
                        and s.trip_ok(v, me, far) and s.may_drive(v, snap) and not s.wheel_yield(v)),
                       key=lambda v: vehicles.ride_score(v, me, far, trip), default=None)
            if (pick and vehicles.ride_score(pick, me, far, trip) > 0.15
                    and (snap.mode == "race" or s.rng.random() < 0.3 + 0.6 * s.p.map_iq)):
                s.drive_to = far               # where the trip goes
                s.vehicle_until = now + 8.0
                return ("vehicle", pick["handle"])
        return best

    def may_drive(s, v, snap):
        """This bot may take vehicle v's wheel: not a Demon at a Warthog's or a Mongoose's (vehicles.DEMON_NO_DRIVE: it rides
        their guns and seats; the owner's ask Nov 7). Race laps excepted: every racer drives."""
        if profiles.kd_warrior(s.p) and getattr(snap, "mode", None) != "race":
            return profiles.kd_vehicle_ok(vehicles.kind_of(v["kind"]), "driver")   # (custom, Nov 29: the Scorpion's)
        return (getattr(snap, "mode", None) == "race" or not profiles.demon_rules(s.p)
                or not (vehicles.demon_no_drive(v["kind"]) or s.ghost_spent(v)))

    def seat_ok(s, v, seat, carrying=False):
        """(custom, Nov 24, the owner) This bot may take seat ("gunner"/"ride", "passenger"/"board") in vehicle v: a
        Demon, Noble or Mythic only a Warthog's or a Gauss Warthog's gun among the Warthogs and Mongooses, and their
        passenger seats only with the objective in hand (vehicles.demon_seat_ok). The other tiers every seat."""
        if profiles.kd_warrior(s.p):        # (custom, Nov 29) a KD Warrior: the Gauss Warthog's gun only (KD_SEATS)
            return profiles.kd_vehicle_ok(vehicles.kind_of(v["kind"]), seat)
        return not profiles.demon_rules(s.p) or vehicles.demon_seat_ok(v["kind"], seat, carrying)

    def wheel_yield(s, v):
        """(custom, Nov 13, owner: "Make wheelman get priority for driving warthogs") A Warthog a Wheelman of ours is on
        his way to drive (director.wheel_dibs_of): any other bot leaves its wheel to him, on foot (a seat or a call
        aboard is still his; one already at a wheel stays there). A Wheelman never yields."""
        d = getattr(s, "wheel_dibs", None)
        return bool(d) and not profiles.wheelman(s.p) and d.get(v["handle"], s.id) != s.id

    def wheel_pick(s, now, me, snap):
        """(custom, Nov 13) A Wheelman's own vehicle (profiles.wheelman): the nearest within WHEEL_SEEK_R it may drive, a
        Warthog first, then another ground vehicle, then an aircraft, a Mongoose last. Empty, or (not Easy) ours with
        a teammate on its gun and nobody at the wheel (vehicles.wheel_open). None: nothing to take."""
        best = None
        for v in snap.vehicles:
            sp = vehicles.spec(v["kind"])
            if not sp or sp["move"] == "none" or not vehicles.usable(v, now, s.duds()) or s.veh_banned(v, now):
                continue
            wheel = s.p.tier != "novice" and v.get("team") == me.team and vehicles.wheel_open(v, snap)
            if (v.get("occupied") and not wheel) or not s.may_drive(v, snap):
                continue
            d = dist(me.pos, Vec(*v["pos"]))
            if d > WHEEL_SEEK_R:
                continue
            k = vehicles.kind_of(v["kind"])
            rank = (3 if k == "mongoose" else 0 if k in vehicles.DEMON_NO_DRIVE and k not in ("gungoose", "ghost")
                    else 2 if sp["move"] == "air" else 1)
            if best is None or (rank, d) < best[0]:
                best = ((rank, d), v)
        return best[1] if best else None

    def kd_pick(s, now, me, snap):
        """(custom, Nov 29) A KD Warrior's Scorpion (profiles.KD_SEATS): the nearest empty one within WHEEL_SEEK_R it may
        drive, none it gave up on. None: nothing to take."""
        best = None
        for v in snap.vehicles:
            if (vehicles.kind_of(v["kind"]) != "scorpion" or v.get("occupied") or not vehicles.usable(v, now, s.duds())
                    or s.veh_banned(v, now) or not s.may_drive(v, snap)):
                continue
            d = dist(me.pos, Vec(*v["pos"]))
            if d <= WHEEL_SEEK_R and (best is None or d < best[0]):
                best = (d, v)
        return best[1] if best else None

    @staticmethod
    def ghost_spent(v):
        """(custom) A Ghost with DEMON_GHOST_BAIL of its body left or less (the snapshot's "left"): a Demon gets out of
        it and does not take it (may_drive). Other vehicles go down with their driver, the owner's ask (a tank too)."""
        left = v.get("left")
        return (vehicles.kind_of(v["kind"]) == "ghost" and isinstance(left, (int, float)) and not isinstance(left, bool)
                and left <= DEMON_GHOST_BAIL)

    @staticmethod
    def trip_ok(v, me, goal):
        """Vehicle v can make a trip to goal: an aircraft anywhere, a ground vehicle not to a goal GROUND_RISE over the
        bot (Spire's core on the spire's top, 37 u up)."""
        return goal.z - me.pos.z <= GROUND_RISE or (vehicles.spec(v["kind"]) or {}).get("move") == "air"

    def board_check(s, me, snap, scores):
        """Boarding: Halo 2 on, Normal and up on foot, an enemy-driven ground vehicle (BOARDABLE) within BOARD_TRY_R that
        is not running at it nose first over BOARD_SPEED (nor passing at twice that): its driver's seat is gone for (a
        hijack; a tank's hull), over any fight there. Not with the objective in hand."""
        if s.game == "ce" or s.p.tactics <= 0.15 or me.has_flag or me.vehicle not in (None, -1):
            return
        best = None
        for v in snap.vehicles:
            if (vehicles.kind_of(v["kind"]) not in vehicles.BOARDABLE or not v.get("occupied")
                    or v.get("team") in (me.team, -1, None) or getattr(s, "board_ban", {}).get(v["handle"], 0.0) > snap.time):
                continue
            # (custom, Nov 8) only one the board itself goes for (plan's board: usable, upright), with a margin: a Ghost
            # tilted on a ledge (up 0.43-0.57) was chosen every tick and refused every tick, and its boarders stood
            # still beside it (Canyon 20261108-002354, 228-246 s: "Im not sure why they were frozen")
            up = v.get("up")
            if not vehicles.usable(v) or (up is not None and up[2] < BOARD_UPRIGHT):
                continue
            vp = Vec(*v["pos"])
            d = dist(me.pos, vp)
            drv = next((p for p in snap.players if p.vehicle == v["handle"] and p.alive and p.team != me.team), None)
            if drv is None:
                continue
            speed = drv.vel.flat() if drv.vel is not None else 0.0
            # a slow tank whose driver looks away from us (BOARD_BLIND) is walked up on from farther (the player's board)
            stalk = (vehicles.kind_of(v["kind"]) in vehicles.TANKS and speed <= BOARD_SPEED / 2 and
                     abs(wrap(math.atan2(me.pos.y - vp.y, me.pos.x - vp.x) - drv.yaw)) > BOARD_BLIND)
            if d > (BOARD_STALK_R if stalk else BOARD_TRY_R):
                continue
            nose = abs(wrap(math.atan2(me.pos.y - vp.y, me.pos.x - vp.x) - s.heading(drv, v))) < math.radians(45)
            if (speed > BOARD_SPEED and nose) or speed > 2 * BOARD_SPEED:
                continue
            if best is None or d < best[0]:
                best = (d, v)
        if best is None:
            return
        scores[("board", best[1]["handle"])] = max(max(scores.values(), default=0.0) + 0.3, 2.6)
        s.note(f"board: the {best[1]['kind']}")

    def grab_ok(s, me, snap, flag, seen):
        """The grab first at their flag (GRAB_R): inside GRAB_R, with no man of theirs seen within 12 u of it or with a
        teammate within GRAB_MATE_R of us (alone and guarded the room is cleared first: a carrier cannot shoot back, and
        the sim's lone pulls on The Pit died 0.9-2.3 s after the grab with nobody of ours within 21 u)."""
        if dist(me.pos, flag) >= GRAB_R:
            return False
        if not GRAB_NEEDS_COMPANY:
            return True
        guarded = any(k in s.per.beliefs and dist(s.per.beliefs[k].pos, flag) < 12 for k in seen)
        return not guarded or any(p.team == me.team and p.alive and p.id != me.id and dist(p.pos, me.pos) < GRAB_MATE_R
                                  for p in snap.players)

    @staticmethod
    def at_wheel(now, me, snap):
        """(upstream 0.3.0, build 20261114-2230) Somebody drives the vehicle we ride: a bot of ours stamped its wheel
        (AT_WHEEL) within the last second and is still in it, or a person rides with us at its wheel (where the game's
        seat is read, PlayerState.driver; elsewhere, and in ours, any person aboard: he may be driving)."""
        d = AT_WHEEL.get(me.vehicle)
        if d is not None and d[0] != me.id and now - d[1] < 1.0 and any(
                p.id == d[0] and p.alive and p.vehicle == me.vehicle for p in snap.players):
            return True
        return any(p.vehicle == me.vehicle and not p.is_bot and p.alive and p.id != me.id
                   and getattr(p, "driver", None) is not False for p in snap.players)

    def duds(s):
        """Vehicles nobody gets into lately (handle -> until), shared by every bot on the map (vehicles.DUD_S)."""
        return s.map.setdefault("_vehicle_duds", {})

    def air_crewed_note(s, now, snap):
        """(custom, Nov 25) When and where this bot last saw each vehicle with somebody in it (handle -> (time, place)):
        one somebody was in lately is no dud (dud_check). The bot's own record, read and written in its own think."""
        seen = s.__dict__.setdefault("veh_crewed", {})
        for v in snap.vehicles or ():
            if v.get("occupied"):
                seen[v["handle"]] = (now, Vec(*v["pos"]))

    def air_board_point(s, now, me, v, vp, want):
        """(custom, Nov 25) Where to stand to get into aircraft v as its pilot: its seat point vp, unless a wall stands
        between vp and the craft's middle (live Spire 20261125-193322: the Banshee set down beside a low wall, its door
        behind it), or this bot's try from that side did not take (air_board_away, set by dud_check): then the nearest point
        AIR_BOARD_R from the middle with an open line to it, not within 60 degrees of the failed side. vp when there is
        none, or not an aircraft's pilot seat."""
        sp = vehicles.spec(v["kind"]) or {}
        if want != "driver" or sp.get("move") != "air" or not (s.game == "reach" or tuple(sp.get("seats", ())) == ("driver",)):
            return vp
        try:
            T = s.T()
        except Exception:
            return vp
        c = Vec(*v["pos"])
        z = c.z + (s.feet(me).z - me.pos.z)          # (the level's probes measure from the feet)
        away = getattr(s, "air_board_away", None)
        away = away[1] if away is not None and away[0] == v["handle"] and now < away[2] else None

        def open_line(p):
            r = math.hypot(c.x - p.x, c.y - p.y)
            return r < 0.3 or T.clearance(Vec(p.x, p.y, z), math.atan2(c.y - p.y, c.x - p.x), r) >= r - 0.1

        if away is None and open_line(vp):
            return vp
        best = None
        for k in range(12):
            a = k * math.pi / 6
            if away is not None and abs(wrap(a - away)) < math.radians(60):
                continue
            p = Vec(c.x + AIR_BOARD_R * math.cos(a), c.y + AIR_BOARD_R * math.sin(a), c.z)
            if not open_line(p):
                continue
            d = math.hypot(p.x - me.pos.x, p.y - me.pos.y)
            if best is None or d < best[0]:
                best = (d, p)
        if best is None:
            return vp
        s.note("air: boarding from its open side")
        return best[1]

    def air_bomb_man(s, now, me, snap):
        """(custom, Nov 25) A Reach bomber's man while its bomb is ready or nearly (rod_next less AIR_BOMB_MAN_EARLY): the
        nearest enemy in sight (visible_enemies) within AIR_BOMB_MAN_R u 3D (not under AIR_BOMB_MAN_MIN) with a clear line
        (line_clear) and, on foot, his feet open to it (air_feet_open); a rider needs only the line. The man it is on
        (air_bomb_on) is kept while he stays so, to AIR_BOMB_MAN_KEEP_R and a line within AIR_BOMB_MAN_LINE_S. None
        otherwise. tools/banshee_sim.py, Boneyard e1: a man 6-18 u off with a line and the bomb ready for 307 s of 1440 s
        flying, the view on his feet 6.1 s; 45 of 138 such windows unbombed had the view on another man, 39 farther."""
        r = getattr(s, "rod", None)
        if (not s.reach_bomber() or (r is not None and r[0] != "to")
                or now < getattr(s, "rod_next", 0.0) - AIR_BOMB_MAN_EARLY):
            s.air_bomb_on = None
            return None
        seen = set(s.per.visible_enemies())
        cur = getattr(s, "air_bomb_on", None)
        v = next((x for x in getattr(snap, "vehicles", ()) or () if x.get("handle") == me.vehicle), None)
        fwd = v.get("fwd") if v is not None else None
        head = (math.atan2(fwd[1], fwd[0]) if fwd is not None and len(fwd) == 3 and math.hypot(fwd[0], fwd[1]) > 1e-3
                else me.yaw)   # (the craft's heading; review Nov 26: its view's where the nose has none flat)
        best = None
        for e in snap.players:
            if (e.team == me.team or not e.alive or e.id == me.id or e.id not in seen
                    or e.id not in s.per.beliefs):
                continue
            keep = e.id == cur
            d = dist(me.pos, e.pos)
            if d < AIR_BOMB_MAN_MIN or d > (AIR_BOMB_MAN_KEEP_R if keep else AIR_BOMB_MAN_R):
                continue
            # (its bomb leaves along the craft's nose: not a man so steep under it that the nose can't come onto him, nor,
            # for a new pick, one behind its heading. Tried without: smoke seed 1, 4 of 7 bombs at men 67-84 deg under it,
            # 1-4 u flat, no kill)
            dep = math.atan2(eye(me).z - e.pos.z, max((e.pos - me.pos).flat(), 1e-6))
            if dep > (AIR_BOMB_MAN_STEEP_KEEP if keep else AIR_BOMB_MAN_STEEP):
                continue
            if not keep and abs(wrap(math.atan2(e.pos.y - me.pos.y, e.pos.x - me.pos.x) - head)) > AIR_BOMB_MAN_AHEAD:
                continue
            if keep:
                if now - s.per.clear_at.get(e.id, -9.0) > AIR_BOMB_MAN_LINE_S:
                    continue
            elif not s.line_clear(now, me, e.id, snap):
                continue
            if e.vehicle in (None, -1) and not s.air_feet_open(now, me, e):
                continue
            if keep:
                best = (-1.0, e.id)
                break
            if best is None or d < best[0]:
                best = (d, e.id)
        s.air_bomb_on = best[1] if best is not None else None
        return s.air_bomb_on

    def air_feet_open(s, now, me, e):
        """(custom, Nov 25) A round's line from a pilot's middle to man e's feet (Terrain.aim_hit, as air_line_clear's to
        his chest): the bomb can reach him. Rechecked every 0.15 s or once either moved 1 u."""
        c = s.__dict__.setdefault("air_feet", {})
        k = c.get(e.id)
        if k is not None and now - k[0] < 0.15 and (k[1] - e.pos).flat() < 1.0 and (k[2] - me.pos).length() < 1.0:
            return k[3]
        T = s.air_terrain()
        if not hasattr(T, "aim_hit"):
            return True
        tgt = e.pos + Vec(0.0, 0.0, 0.2)
        d = dist(me.pos, tgt)
        hit = T.aim_hit(me.pos, math.atan2(tgt.y - me.pos.y, tgt.x - me.pos.x),
                        math.atan2(tgt.z - me.pos.z, max((tgt - me.pos).flat(), 1e-6)), reach=d)
        ok = hit is None or dist(hit, tgt) < 1.0
        c[e.id] = (now, e.pos, me.pos, ok)
        return ok

    def bomb_release(s, now, me, v, e, d, ya, pa, r, act):
        """(custom, Nov 25) The kept bomb's shot on e, the view on his feet within r and inside REACH_BOMB_R (air_snap_bomb):
        True to let go now. (c) the boost let off this tick, and never past AIR_REL_MAX_SPD; (a) the craft's own nose
        (v["fwd"]) not climbing and within AIR_REL_NOSE_R of him left/right, or within r at the look's last chance
        (Nov 29, bomb_last_chance; the 0.5 s settle out); (b) past AIR_REL_NEAR_R only when he leaves the line first
        (bomb_leaving) or the craft is at its nearest (closing under AIR_REL_CLOSING_MIN, or 15 u more than AIR_REL_WAIT_MAX
        off), or after AIR_REL_HOLD_MAX on him. Each man's clock apart (s.rel_on: id -> [first, last, nose off]), dropped
        AIR_REL_GAP s after the view leaves him. Live Spire 20261125-193322: all 15 kept bombs went at 17-19 u, the tick he
        came into reach; 3 of the 4 under 9 u/s killed, none of the 9 at 12-27 u/s. tools/banshee_sim.py (15 Boneyard
        games, Nov 25): bombs with the flight path within 30 deg of him killed 62%, past 45 deg 9%"""
        ons = getattr(s, "rel_on", None)
        if not isinstance(ons, dict):
            ons = s.rel_on = {}
        for k in [k for k, x in ons.items() if now - x[1] > AIR_REL_GAP]:
            del ons[k]
        st = ons.get(e.id)
        if st is None:
            st = ons[e.id] = [now, now, None]
        st[1] = now
        held = now - st[0]
        # (c) not boosted, not too fast
        if act.fire2:
            act.fire2, act.vertical = False, 0.0              # (Bot.boost: a Reach Banshee's boost is the vertical input)
        # (custom, Dec 1) its own speed over AIR_VEL_WINDOW of its places (air_vel): me.vel took every read gap for 1/30 s.
        # Live Renegade 20261201-195932: me.vel read over 12 u/s on 18% of its pilots' rows (0 on 3%), its places on 1%;
        # all 70 "too fast" holds came at 3-9 u/s
        mv, ev = s.air_vel(now, me), game_vel(e)
        if mv.length() > AIR_REL_MAX_SPD:
            s.note("air: bomb held, too fast")
            return False
        # (a) the craft's nose on him too: left and right only. (Nov 26, live Island + 2 Boneyard traces: a Reach Banshee's
        # body sits 15-25 deg above the view at all times, the 23 bombs that went too (10 kills), so its pitch said "not
        # on him" on 1500+ ticks with a man in the bomb's reach. The bomb goes along the view; a nose climbing holds it)
        fwd = v.get("fwd") if v is not None else None
        if fwd is not None and len(fwd) == 3 and math.atan2(fwd[2], math.hypot(fwd[0], fwd[1])) > 0.0:
            s.note("air: bomb held, the nose climbing")
            return False
        # (custom, Dec 1, the owner: "THey did shoot more so that is a positive, but they seemed to miss more also") a
        # steady look first, every way it goes (the 5 deg nose and the last chance too): the view on him AIR_REL_SETTLE_S
        # and turning under AIR_REL_TURN_MAX (air_view_turn), unless on him AIR_REL_HOLD_MAX. 73 bombs since Nov 26
        # (live Boneyard 20261126-200304, Forge World x3, Breakneck, Renegade 20261201-195932): on him under 0.25 s 0
        # kills of 13, 0.25 s or more 19 of 60. Replayed over them, the settle and a 60 deg/s turn limit drop 15 bombs
        # and no kill (a 30 deg/s limit would have dropped 2 kills). Renegade, after the Nov 29 settle came out: 9 of its
        # 29 bombs on a look under 0.25 s, 22 of 31 hit nobody
        if held < AIR_REL_SETTLE_S:
            s.note("air: bomb held, the aim settling on him")
            return False
        turn = s.air_view_turn(now)
        if turn is not None and turn > AIR_REL_TURN_MAX and held < AIR_REL_HOLD_MAX:
            s.note("air: bomb held, the view still swinging")
            return False
        if fwd is not None and len(fwd) == 3:
            ny = math.atan2(fwd[1], fwd[0])
            # (Nov 26, live Boneyard 20:03: 18 bombs; the nose under 5 deg off him left/right killed 5 of 6, 5-15 deg 0 of
            # 5, past 15 deg 1 of 8 - the view on his feet within 1 deg on nearly all) The bomb waits for the nose within
            # AIR_REL_NOSE_R, but (custom, Nov 29, the owner: "keep the 5 degree rule, but make it to where they shoot
            # anyway") not past the look's last chance (bomb_last_chance): then the nose within r of him (11 deg at 15 u,
            # the yaw off scaled by the view's cos(pitch), live 20:03's window), AIR_REL_NOSE_LOOSE after AIR_REL_HOLD_MAX.
            # Live Breakneck 20261129-144004: the view on a man in reach 0.27-0.47 s at a time (the walls and the roof
            # turn it) and the nose within 5 deg on 5 of its 15 lined-up looks, so 10 went with no bomb. The Nov 26
            # AIR_REL_AIM_S 0.5 s settle is out (the look rarely lasted it; the kept view holds it, kept_bomb_aim)
            off = abs(wrap(ya - ny))
            st[2] = off
            if off >= AIR_REL_NOSE_R:
                why = s.bomb_last_chance(now, me, e, d, held)
                wide = AIR_REL_NOSE_LOOSE if held >= AIR_REL_HOLD_MAX else r
                if why is None or off * math.cos(pa) >= wide:
                    s.note("air: bomb held, the nose not on him yet")
                    return False
                s.note("air: bomb, last chance: " + why)
        # (b) nearer than the first tick at 18 u while still closing on him
        if d > AIR_REL_NEAR_R and held < AIR_REL_HOLD_MAX:
            to, rel = e.pos - me.pos, mv - ev
            closing = (rel.x * to.x + rel.y * to.y + rel.z * to.z) / max(d, 1e-6)
            if closing > AIR_REL_CLOSING_MIN:
                t = (d - AIR_REL_NEAR_R) / closing
                if t <= AIR_REL_WAIT_MAX and not s.bomb_leaving(me, e, t, mv, ev):
                    s.note("air: bomb held for 15 u")
                    return False
            s.note("air: bomb at 15-18 u, he leaves the line or it is at its nearest")
        return True

    def bomb_last_chance(s, now, me, e, d, held):
        """(custom, Nov 29) Why this look at e is about to end, or None (bomb_release: the bomb goes without the 5 deg
        nose then). The view kept on him through the guards (kept_bomb_aim) within AIR_REL_LAST_EARLY of its end; he
        leaves the bomb's reach or its line within AIR_REL_LAST_LOOK s (bomb_leaving: also a run not on him, whose view
        moves on); AIR_REL_HOLD_MAX on him; or, the view not kept, AIR_REL_LAST_S on him (the guards turn it any tick)."""
        aim, on = getattr(s, "bomb_aim", None), getattr(s, "bomb_aim_on", None)
        kept = (aim is not None and len(aim) > 3 and aim[0] == now and on is not None and on[0] == e.id)
        if kept and now - on[1] >= AIR_BOMB_AIM_KEEP_S - AIR_REL_LAST_EARLY:
            return "the held look ends"
        lo, hi = REACH_BOMB_R
        mv, ev = s.air_vel(now, me), game_vel(e)          # (custom, Dec 1: the game-time speeds, bomb_release)
        to, rel = e.pos - me.pos, mv - ev
        closing = (rel.x * to.x + rel.y * to.y + rel.z * to.z) / max(d, 1e-6)
        if not lo <= d - closing * AIR_REL_LAST_LOOK <= hi:
            return "he leaves its reach"
        if s.bomb_leaving(me, e, AIR_REL_LAST_LOOK, mv, ev):
            return "he leaves the line"
        if held >= AIR_REL_HOLD_MAX:
            return "a second on him"
        if not kept and held >= AIR_REL_LAST_S:
            return "a short look"
        return None

    def bomb_leaving(s, me, e, t, mv=None, ev=None):
        """(custom, Nov 25) A man under the view will be out of the bomb's line t s on (bomb_release): the run is not
        diving on him (its view moves on), or at both on their way he is under the nose steeper than AIR_REL_STEEP, or the
        level is between (Terrain.shot_los). mv / ev (Dec 1): the game-time speeds (air_vel, game_vel)."""
        run = getattr(s, "air_run", None)
        if run is None or run[0] != "in" or run[1] != e.id:
            return True
        mf = me.pos + (me.vel if mv is None else mv) * t
        ef = e.pos + (e.vel if ev is None else ev) * t
        if math.atan2(mf.z - ef.z, max(math.hypot(ef.x - mf.x, ef.y - mf.y), 1e-6)) > AIR_REL_STEEP:
            return True
        T = s.T() if s.map is not None else None
        los = getattr(T, "shot_los", None)
        return los is not None and not los(mf, ef)

    def dud_check(s, now, dt, me, v):
        """Whether v may still be gone for: vehicles.usable, and the time this bot has stood within DUD_NEAR of it on the
        way in without getting in under DUD_S (then it is a dud for everyone DUD_FOR s)."""
        duds = s.duds()
        if not vehicles.usable(v, now, duds):
            return False
        t = getattr(s, "veh_try", None)
        # (an empty one only: a teammate's, a person's above all, is never shunned for a seat that did not take)
        if not v.get("occupied") and dist(me.pos, Vec(*v["pos"])) < vehicles.DUD_NEAR:
            t = s.veh_try = [v["handle"], 0.0] if t is None or t[0] != v["handle"] else t
            t[1] += dt
            if t[1] > vehicles.DUD_S:
                # (custom, Nov 25) an aircraft somebody was in lately and still where it was left is no dud: a seat
                # that did not take from one side is tried from another (air_board_point), the clock again. Live
                # Spire 20261125-193322: the owner's Banshee, left by a low wall, banned for everyone 120 s after
                # bot 8's 10 s by it (21 Use presses from behind the wall); it stood empty 92 s of those 120
                seen = getattr(s, "veh_crewed", {}).get(v["handle"])
                if (seen is not None and now - seen[0] < AIR_DUD_PROVEN
                        and dist(Vec(*v["pos"]), seen[1]) < s.VEH_BAN_MOVED
                        and (vehicles.spec(v["kind"]) or {}).get("move") == "air"):
                    c = Vec(*v["pos"])
                    s.air_board_away = (v["handle"], math.atan2(me.pos.y - c.y, me.pos.x - c.x), now + 20.0)
                    s.veh_try = [v["handle"], 0.0]
                    s.vehicle_until = max(getattr(s, "vehicle_until", 0.0), now + 4.0)
                    s.note(f"air: the {v['kind']} was flown lately, no dud: another side")
                    return True
                duds[v["handle"]], s.veh_try = now + vehicles.DUD_FOR, None
                s.note(f"vehicle: cannot get into the {v['kind']}, leaving it")
                return False
        return True

    @staticmethod
    def theft(me, snap):
        """An enemy is running with our flag (CTF) or with the Invasion core while we defend it."""
        f = (snap.flags or {}).get(me.team)
        if f is not None and f.state == "carried" and f.carrier not in (None, -1):
            return True
        return (snap.mode == "invasion" and snap.inv_core_carrier is not None and snap.inv_attackers != me.team
                and not snap.inv_armed)

    @staticmethod
    def zone_at(snap, point):
        """The size of the objective zone a post is in (Invasion's territories, Territories, Infection's havens,
        Headhunter's drop points), or None when the post is not one. (Headhunter's runners stood still on their drop
        point, no input, 41-65% of Normal to Legendary's standing time: Boardwalk, logs/tmp/stand_why.py)"""
        zones = list(zip(snap.inv_zones, snap.inv_zone_r)) if snap.mode == "invasion" else \
            [(z, r) for z, r, o in snap.obj_zones] if snap.mode in ("territories", "infection", "headhunter") else []
        best = min(zones, key=lambda zr: dist(zr[0], point), default=None)
        return best[1] if best is not None and dist(best[0], point) < best[1] + 0.5 else None

    def held_zone(s, snap):
        """(centre, radius) of the zone this bot's post is to be held from inside (an Invasion attacker's territory, an
        Infection zone, the hill), else None: the zones the post leash keeps it in (role "defender")."""
        if getattr(s, "stay_at", None) is not None:
            return s.stay_at, STAY_HOLD_R             # on a loose objective it works by standing on it (stay_on)
        o = s.order
        if o.role != "defender" or o.point is None:
            return None
        if snap.mode == "invasion" and snap.inv_attackers == s.team and snap.inv_phase in (1, 2):
            zones = list(zip(snap.inv_zones, snap.inv_zone_r))
        elif snap.mode == "infection":
            # (not Territories: both teams' holders fought inside the same zone and it stayed contested, the sim's
            # Boneyard 4 takes against 9 without, 32 points against 109: logs/tmp/invasion_regress/zonesim.py)
            zones = [(z, r) for z, r, _ in snap.obj_zones]
        elif snap.mode == "king" and snap.hill is not None:
            zones = [(snap.hill, snap.hill_r or DEFEND_R)]
        else:
            return None
        best = min(zones, key=lambda zr: dist(zr[0], o.point), default=None)
        return best if best is not None and dist(best[0], o.point) < 3.0 else None

    def out_of_held(s, me, snap, q):
        """In the zone it holds (held_zone) and q outside it: a gun there is no step 'on its way' (keep_role's
        UPGRADE_ON_WAY). Live Boneyard B22 R1: the Elites' 12.0 s uncontested hold of the south territory ended with the
        lone holder stepping 1.4 u out for a gun lying 1.8 u off (B14 R1 the same)."""
        z = s.held_zone(snap)
        if z is None:
            return False
        c, r = z
        return (me.pos - c).flat() <= r + 0.3 and abs(me.pos.z - c.z) < 2.0 and (q - c).flat() > r

    def keep_in_zone(s, me, snap, act):
        """A zone holder in its zone fights from inside it: the fight's steps (band, strafe, juke, chase) lose their
        outward part past 0.7 of the zone's size, and past 0.85 of it it steps back in. Live Boneyard B9-B12, the
        attackers' phase 1 holds: 13 of 18 ended with the holder 1.2-2.7 u out of a box 0.86 u to its edge fighting
        (logs/tmp/invasion_regress/holdends.py), none held the 20 s a capture takes. Within ZONE_STEP_IN of it on its
        floor, the line in clear, it fights its way in: the steps toward or away from the man become steps into the zone,
        the strafe kept (B13 R1: the Elites' fights on the platform 1-4 u off the territories, 7.5 s in in 270 s)."""
        z = s.held_zone(snap)
        if z is None or me.vehicle != -1:
            return
        c, r = z
        ox, oy = me.pos.x - c.x, me.pos.y - c.y
        d = math.hypot(ox, oy)
        h, m = act.yaw + math.atan2(act.strafe, act.forward), min(1.0, math.hypot(act.forward, act.strafe))
        vx, vy = m * math.cos(h), m * math.sin(h)
        ux, uy = (ox / d, oy / d) if d > 1e-3 else (0.0, 0.0)
        out = vx * ux + vy * uy
        # (the step in: an Invasion territory or a loose objective it stays on; a hill's taker waits outside for company,
        # KOTH-STATIC-10, stage. A core's or flag's origin sits up to 0.8 u over the feet: Spire 20261105-143525)
        stay = getattr(s, "stay_at", None) is not None
        if (snap.mode == "invasion" or stay) and r + 0.3 < d <= r + ZONE_STEP_IN and \
                abs(me.pos.z - c.z) < (1.2 if stay else 0.6) and \
                s.T().clearance(s.feet(me), math.atan2(-uy, -ux), far=d) >= d - r:
            vx, vy = vx - out * ux - 0.9 * ux, vy - out * uy - 0.9 * uy
            n = math.hypot(vx, vy)
            cy, sy = math.cos(act.yaw), math.sin(act.yaw)
            act.forward, act.strafe = (vx * cy + vy * sy) / max(1.0, n), (-vx * sy + vy * cy) / max(1.0, n)
            act.sprint = False
            s.note("fight: stepping into the zone")
            return
        if d > r + 0.3 or abs(me.pos.z - c.z) > 2.0:
            return                                   # not in it: the post brings it in
        if d > 0.7 * r and out > 0.0:
            vx, vy = vx - out * ux, vy - out * uy
        if d > 0.85 * r:
            vx, vy = vx - 0.6 * ux, vy - 0.6 * uy
        n = math.hypot(vx, vy)
        if n > 1.0:
            vx, vy = vx / n, vy / n
        if (vx, vy) != (m * math.cos(h), m * math.sin(h)):
            cy, sy = math.cos(act.yaw), math.sin(act.yaw)
            act.forward, act.strafe = vx * cy + vy * sy, -vx * sy + vy * cy
            act.sprint = False
            s.note("fight: in the zone")

    @staticmethod
    def loose_point(me, snap):
        """Where an objective this bot may take lies loose (the Invasion core or Breakpoint's bomb for the attackers,
        Assault's bomb, a Stockpile flag not in our goal), the nearest; None. Race: this racer's next gate (walked onto
        all the way, move_to's last steps: live Rat Race, bots stopped 1.1-1.6 u off a gate the brain counts at 1.05)."""
        if snap.mode == "race":
            return snap.race_next.get(me.id)
        if snap.mode == "invasion":
            # (Breakpoint's armed bomb: the defenders' to walk onto and disarm, never the attackers' to take again)
            ok = ((snap.inv_attackers == me.team) != snap.inv_armed) and snap.inv_core is not None                 and snap.inv_core_carrier is None
            return snap.inv_core if ok else None
        if snap.mode not in ("assault", "stockpile"):
            return None
        goals = snap.obj_goals.get(me.team) or [] if snap.mode == "stockpile" else []
        # (Assault's armed bomb, as Breakpoint's: the one on our goal ours to walk onto and disarm, ours on theirs never
        # taken again; modes.Watch marks it)
        free = [it["pos"] for it in snap.obj_items if it["carrier"] is None and (
                it.get("armed") == me.team if it.get("armed") is not None else
                it.get("team", 8) in (8, me.team) and not any(dist(it["pos"], g) < 2.0 for g in goals))]
        return min(free, key=lambda q: dist(q, me.pos), default=None)

    @staticmethod
    def return_point(me, snap):
        """Where an objective of the other side's to take lies dropped for this bot to return by standing on it: the
        Invasion core or Breakpoint's bomb off its stand (a defender's: Reach takes it home after the variant's Core
        Return Time on it, 30 s on the tested Tempest), our CTF flag dropped; None."""
        if snap.mode == "invasion":
            ok = (snap.inv_attackers != me.team and not snap.inv_armed and snap.inv_core is not None
                  and snap.inv_core_carrier is None and snap.inv_stand is not None
                  and (snap.inv_core - snap.inv_stand).flat() > 1.5)
            return snap.inv_core if ok else None
        f = (snap.flags or {}).get(me.team) if snap.mode == "ctf" else None
        return f.pos if f is not None and f.state == "dropped" else None

    def stay_on(s, scores, me, snap, seen):
        """On a loose objective it works by standing on it (stay_at: within STAY_R of grab_point, on foot): the core or
        a bomb to take or disarm, the core or our flag to return. It stays on it until it is done: the walk onto it
        (STAY_SCORE) over every post, gun, hunt, ride and reposition; a fight is fought from on it (held_zone:
        keep_in_zone holds its steps within STAY_HOLD_R). It leaves only to save its life: shield gone, body under
        half, a man in sight (a retreat then still counts). Live Spire 20261105-143525: the core lay loose 129 s 9.6 u
        short of the delivery point, never returned; 26 defender visits within 2 u of it, the median 1.8 s, each ended
        by a new post, a gun, a fight 2-6 u off or a reposition after a kill (tools/test_core_stay.py)."""
        q = getattr(s, "stay_at", None)
        if q is None:
            return
        dying = bool(seen) and me.health < 0.5 and (me.shield < 0.05 or snap.shieldless)
        # (never under what its objective scored already: a runner at the stand weighs it 2+ over a new fight)
        job = max([STAY_SCORE] + [v for k, v in scores.items() if k[0] == "objective"])
        for k in [k for k in scores if not (k[0] == "fight" or (k[0] == "retreat" and dying))]:
            del scores[k]
        scores[("objective", q)] = job

    def skull_point(s, now, me, snap):
        """(upstream 0.3.0, build 20261118-1525) Headhunter: the skull lying nearest, the bot's loose objective: walked
        onto all the way (move_to's last steps) and stood on from STAY_R off (stay_on), never taken with Use
        (on_loose_objective reads loose_point, None in Headhunter). The game hands a skull over within about 0.5 u. His
        live Boardwalk Nov 17: bots ordered onto skulls stopped 0.6-1.0 u off them, 30 to 40 skulls lay about by the
        fourth minute, some for three minutes with bots beside them. One the bot has been by (within SKULL_BY) SKULL_TRY
        s without taking lies where feet do not reach, as one it is held by (within STAY_R) SKULL_PIN s and cannot get
        to: left alone SKULL_LEAVE s. (custom, Nov 24) Who banks and where stays our brain's (brain/headhunter.py,
        director.hh_bankers)."""
        left = s.__dict__.setdefault("skull_left", {})
        key = lambda q: (round(q.x, 1), round(q.y, 1), round(q.z, 1))   # noqa: E731
        best = min((it["pos"] for it in (getattr(snap, "obj_items", None) or [])
                    if it.get("carrier") is None and left.get(key(it["pos"]), 0.0) <= now),
                   key=lambda q: dist(q, me.pos), default=None)
        k = key(best) if best is not None and abs(best.z - me.pos.z) < 2.0 else None
        flat = (best - me.pos).flat() if k is not None else 99.0
        since = s.__dict__.setdefault("skull_since", {})     # reach -> (the skull, since when the bot is within it)
        for reach, limit in ((SKULL_BY, SKULL_TRY), (STAY_R, SKULL_PIN)):
            if flat >= reach or since.get(reach, (None, 0.0))[0] != k:
                since[reach] = (k if flat < reach else None, now)
            elif now - since[reach][1] > limit:
                left[k] = now + SKULL_LEAVE
                return None
        return best

    @staticmethod
    def on_loose_objective(me, snap, reach=0.9):
        # (0.9: the pickups came 0.07-0.59 u off the objective, Breakpoint's bomb and Spire's core; from 1.6, kept since
        # Breakpoint's pedestal held attackers 1.38-1.66 u off it, Use only swapped their guns for the one lying by
        # Spire's stand and turned their view off the defenders there: no carrier in 256 s of phase 3, live. Getting in
        # close is move_to's last steps)
        """Where the objective it stands on and may take lies (None: not on one): loose_point's within reach (Use on an
        armed bomb on our goal disarms it). Picking up is take()."""
        q = Bot.loose_point(me, snap) if snap.mode != "race" else None     # (a gate is run through: nothing to take)
        return q if q is not None and dist(me.pos, q) < reach else None

    @staticmethod
    def use_flag_point(me, snap, game, reach=0.9):
        """H2A's CTF flag is taken with Use, as a gun (native/h4f.cpp f_interaction); the other games take it by walking
        onto it. The other team's flag, not carried, within reach: where to hold Use (take); None. (Live Lockdown Multi
        Flag CTF, Nov 6 s177: runners stood 0.41-0.89 u from red's flag 122 rows, Use in none of them, 0-0)"""
        if game != "h2a" or snap.mode != "ctf" or me.has_flag:
            return None
        f = (snap.flags or {}).get(1 - me.team % 2)
        return f.pos if f is not None and f.state != "carried" and dist(me.pos, f.pos) < reach else None

    def take(s, me, act, pos):
        """Pick up the objective at pos: Use held with the view on it. Reach's Use takes what the view is on: with a gun
        lying on the CTF stand it swapped guns instead (Boardwalk, live: a runner 50 s on the flag), and a Spire runner
        0.6 u off the core held Use 45 s looking past it (live; the pickups came as a view swept over it). The walk
        keeps its way under the turned view. Halo 2 takes on a press, not a hold (TAKE_TAP): Use tapped there. Live
        Triplicate Oddball 20261112-204733: all 26 bot pickups came on a fresh press; in all 9 spells of a bot on the loose
        ball 2.8-8.9 s with no pickup Use was held throughout (upstream 0.3.0, build 20261112-2117; a method now, it reads
        the game). Every other game holds Use as before."""
        move, sp = act.yaw + math.atan2(act.strafe, act.forward), math.hypot(act.forward, act.strafe)
        act.yaw, act.pitch = angles_to(eye(me), pos)
        act.forward, act.strafe = sp * math.cos(move - act.yaw), sp * math.sin(move - act.yaw)
        if getattr(s, "game", None) in TAKE_TAP:
            act.action = (getattr(s, "now", 0.0) % TAKE_TAP_S) < TAKE_TAP_S / 2   # down half the beat, up half
        else:
            act.action = True

    def hog_board_seat(s, me, v, handle):
        """(custom, Nov 28) The seat of a Reach Warthog a boarder goes for: of those with a man in (vehicles.warthog_taken:
        the driver, the passenger, the gunner; the owner: all three), the one whose prompt spot is nearest us, kept for
        this vehicle while that seat stays taken (s.hog_seat). None: not a Reach Warthog, or its facing unread (the
        old rule then: the driver's door, the middle's 2.6 u)."""
        if getattr(s, "game", None) != "reach" or (v["kind"] not in vehicles.WARTHOG_KINDS
                                                  and vehicles.kind_of(v["kind"]) not in vehicles.WARTHOG_KINDS):
            return None
        taken = vehicles.warthog_taken(v)
        if not taken or vehicles.warthog_spot(v, taken[0]) is None:
            return None
        keep = getattr(s, "hog_seat", None)
        if keep is not None and keep[0] == handle and keep[1] in taken:
            return keep[1]

        def far(k):
            p = vehicles.warthog_spot(v, k, vehicles.BOARD_STAND)
            return math.hypot(me.pos.x - p[0], me.pos.y - p[1])
        seat = min(taken, key=far)
        s.hog_seat = (handle, seat)
        return seat

    @staticmethod
    def seat_point(v, seat, side=1, close=False):
        """Where to stand to get into a vehicle's seat: the driver's door is front left, a gun at the back (a Warthog's
        turret, an Elephant's guns), by the vehicle's facing; its middle when the facing is not read. A Falcon's guns
        are at its side doors, one each side (side +1 left, -1 right). (upstream 0.3.0, build 20261115-0215) close
        (Halo: CE, which seats a player by the seat nearest him): right by the hull, 1.0 u behind and 0.8 u to the side
        (2 u behind, his bots pressed Use where CE seats nobody: they stood at a person's Warthog until he reversed into
        them, Nov 15), and a Warthog's passenger door front right. (custom, Nov 24, the owner: "front-right passenger
        door in CE only") every other game keeps the passenger at the front left, as before."""
        c = Vec(*v["pos"])
        f = v.get("fwd")
        sp = vehicles.spec(v["kind"])
        if not f or not sp or sp["move"] == "none":
            return c
        n = math.hypot(f[0], f[1]) or 1.0
        fx, fy = f[0] / n, f[1] / n
        if seat == "gunner" and vehicles.kind_of(v["kind"]) == "falcon":
            # (it stood 1 u behind his Falcon 12 s, as far from both side guns, by neither door; botcore takes the
            # gun nearest the bot)
            return Vec(c.x - fy * 1.6 * side, c.y + fx * 1.6 * side, c.z)
        if seat == "gunner" and "gunner" in sp["seats"]:
            back = 1.0 if close or sp["move"] == "air" else 2.0
            return Vec(c.x - fx * back, c.y - fy * back, c.z)
        out = 0.8 if close else 1.3
        if close and seat == "passenger" and vehicles.kind_of(v["kind"]) in ("warthog", "rwarthog", "gauss", "thog"):
            out = -out                                                        # front right (CE only)
        return Vec(c.x + fx * 0.3 - fy * out, c.y + fy * 0.3 + fx * out, c.z)   # front left

    def weak_point(s, me, k, b, snap, gun):
        """Where an explosive or gauss shot goes on a tank (guide 17 §4.4; Reach's materials: its back hatch takes 3x a
        large explosion and 2x a direct hit): its rear, when we are behind its beam; else where he is. On foot too, with
        a gun that kills vehicles (audit §4.4: rockets never went at the hatch)."""
        p = snap.player(k)
        pv = next((x for x in snap.vehicles if x["handle"] == p.vehicle), None) if p is not None and p.vehicle != -1 \
            else None
        f = pv.get("fwd") if pv is not None else None
        if ((gun not in ("cannon", "rocket_hog", "revenant_mortar", "gauss") and gun not in VEHICLE_KILLERS)
                or not f or math.hypot(f[0], f[1]) < 0.1
                or vehicles.kind_of(pv["kind"]) not in vehicles.TANKS):
            return b.pos
        n = math.hypot(f[0], f[1])
        if f[0] * (me.pos.x - b.pos.x) + f[1] * (me.pos.y - b.pos.y) >= 0:
            return b.pos                                  # in front of its beam: the hatch is out of sight
        return Vec(b.pos.x - f[0] / n * 0.8, b.pos.y - f[1] / n * 0.8, b.pos.z)

    # Halo 4's Mantis (Nov 7: the machine gun on the main trigger, the rockets on the second, the melee a stomp
    # on everyone and every vehicle in its radius). The rockets come out by the hold's length, a magazine's worth at
    # most: live, a bot's second trigger held 0.25 s fired 1 rocket, 1.0 s 2, then the last of a 4-rocket magazine;
    # a player's recorded holds in the Mantis ran 1.6-3.2 s, median 2.1 (Ragnarok 20261107-130445). INFERRED, not
    # measured: the stomp's reach, the rockets' range, the salvo's reload
    MANTIS_STOMP_R, MANTIS_STOMP_EVERY = 4.0, 1.5       # u, s
    MANTIS_ROCKET_R, MANTIS_ROCKET_EVERY = (8.0, 40.0), 5.0
    MANTIS_TAP, MANTIS_LOCK = 0.6, 2.1                  # s: held at a man (1-2 rockets) / at a vehicle (lock, salvo)

    def mantis_weapons(s, now, me, v, snap, tid, b, aim_at, act):
        """The Mantis pilot's other two weapons (its machine gun is drive's act.fire): the stomp (melee) when an enemy
        on foot or an enemy vehicle is within MANTIS_STOMP_R of it; the rockets (fire2) at the man or vehicle aimed at
        in MANTIS_ROCKET_R, a tap at a man, held MANTIS_LOCK for a vehicle's lock, one salvo every MANTIS_ROCKET_EVERY."""
        mp = Vec(*v["pos"])
        foes = [p.pos for p in snap.players if p.team != me.team and p.alive and p.vehicle == -1]
        foes += [Vec(*x["pos"]) for x in snap.vehicles
                 if x.get("team") not in (None, -1, me.team) and x.get("riders", 0) and not x.get("dead")]
        if now >= getattr(s, "stomp_next", 0.0) and any((q - mp).flat() < s.MANTIS_STOMP_R and abs(q.z - mp.z) < 3.0
                                                         for q in foes):
            act.melee, s.stomp_next = True, now + s.MANTIS_STOMP_EVERY
            s.note("mantis: stomp")
        foe = snap.player(tid)
        d = dist(me.pos, b.pos)
        if now < getattr(s, "rocket_until", 0.0):
            act.fire2 = True                          # (a press under way is held through)
        elif (now >= getattr(s, "rocket_next", 0.0) and s.MANTIS_ROCKET_R[0] <= d <= s.MANTIS_ROCKET_R[1]
              and s.aim.on_target(me, aim_at)):
            lock = foe is not None and foe.vehicle not in (None, -1)
            s.rocket_until = now + (s.MANTIS_LOCK if lock else s.MANTIS_TAP)
            s.rocket_next = now + s.MANTIS_ROCKET_EVERY
            act.fire2 = True
            s.note("mantis: rockets" + (" (locking the vehicle)" if lock else ""))

    def crew_target(s, me, snap, v, seen, own=False):
        """Who a seat shoots, or the driver keeps the guns' arc on (guide 17 §4.5): the man in sight that our gunner's
        view is on (a person's or a bot's: the snapshot's view), else, for a gun hung on one side of the vehicle (a
        Falcon's), those on that side (it cannot swing across); of them the one the gun should fight (vehicle_pick:
        own, the gunner itself, or the driver steering for it), a passenger the closest. None: nobody in sight (or
        nobody worth the gun's shot)."""
        seen = [k for k in seen if s.gun_reach(me, v, k, snap)]   # (custom, Nov 20: GUN_DEPRESS, Bot.gun_reach)
        if not seen:
            return None
        bel = s.per.beliefs
        if not own and v is not None:
            for p in snap.players:
                if p.id != me.id and p.alive and p.team == me.team and p.vehicle == v["handle"] and p.gunner_seat:
                    on = min(seen, key=lambda k: abs(wrap(math.atan2(bel[k].pos.y - me.pos.y, bel[k].pos.x - me.pos.x)
                                                          - p.yaw)))
                    if abs(wrap(math.atan2(bel[on].pos.y - me.pos.y, bel[on].pos.x - me.pos.x) - p.yaw)) < 0.3:
                        return on
        side = 1 if me.turret.endswith("left") else -1 if me.turret.endswith("right") else 0
        f = v.get("fwd") if v is not None else None
        if own and side and f and math.hypot(f[0], f[1]) > 0.1:
            head = math.atan2(f[1], f[0])
            mine = [k for k in seen if side * wrap(math.atan2(bel[k].pos.y - me.pos.y, bel[k].pos.x - me.pos.x) - head) > 0]
            seen = mine or seen
        if own or s.seat == "driver":
            return s.vehicle_pick(me, v, "gunner", seen, snap)
        return min(seen, key=lambda k: dist(me.pos, bel[k].pos))

    def gun_reach(s, me, v, k, snap):
        """(custom, Nov 20) Whether this seat's gun can hit enemy k at all: not a man in our own vehicle (a boarder), and
        for a mounted gun not one more than GUN_DEPRESS rad below where its shot leaves (turret_origin, else the seat's
        gun height). A passenger's own gun only the first."""
        p, b = snap.player(k), s.per.beliefs.get(k)
        if p is None or b is None:
            return True
        if me.vehicle not in (None, -1) and p.vehicle == me.vehicle:
            return False
        if s.seat != "gunner" or v is None:
            return True
        origin = getattr(me, "turret_origin", None)
        if origin is None:
            h = vehicles.gun_height(getattr(me, "turret", "") or "", vehicles.kind_of(v["kind"]))
            origin = me.pos + Vec(0, 0, h if h is not None else EYE)
        aim = b.pos + Vec(0, 0, aim_height(False, crouched(p)))
        return math.atan2(aim.z - origin.z, max((aim - origin).flat(), 1e-3)) >= -GUN_DEPRESS

    def boarded_by(s, me, snap):
        """(custom, Nov 20) An enemy alive in our vehicle (he boarded it), or None."""
        if me.vehicle in (None, -1):
            return None
        return next((p.id for p in snap.players if p.alive and p.team != me.team and p.vehicle == me.vehicle), None)

    FORWARD_GUNS = {"ghost", "banshee", "chopper", "gungoose", "hornet", "sabre", "seraph", "revenant"}

    def vehicle_pick(s, me, v, seat, seen, snap):
        """The man in sight this seat's gun should fight (vehicles.target_score: guide 17 §4.2), the nearer of equals;
        None when its gun has nothing worth a shot (Reach's rocket hog holding fire on men on foot)."""
        kind = vehicles.kind_of(v["kind"]) if v is not None else None
        gun = vehicles.seat_gun(kind, seat) if kind else None
        if gun is None or not seen:
            return min(seen, key=lambda k: dist(me.pos, s.per.beliefs[k].pos)) if seen else None
        head, fwd_gun = s.heading(me, v), seat == "driver" and kind in s.FORWARD_GUNS
        own = snap.flags.get(me.team) if snap.flags else None
        air = (vehicles.spec(kind) or {}).get("move") == "air" and seat == "driver"
        best, top = None, 0.0
        tank = kind in ("scorpion", "wraith") and seat == "driver"
        hog = kind in HOG_GUNS and seat == "gunner"   # (custom, Nov 15) a Warthog's gun (HOG_GUNS)
        rocket = hog and kind == "rwarthog"
        ground_ok = rocket and not s.vehicle_in_sight(me, snap, seen, RHOG_VEHICLE_R)
        bands = {}                                   # (custom, Nov 13) a tank driver's: k -> (score, band)
        for k in seen:
            b, p = s.per.beliefs[k], snap.player(k)
            if p is None:
                continue
            pv = next((x for x in snap.vehicles if x["handle"] == p.vehicle), None) if p.vehicle != -1 else None
            d = dist(me.pos, b.pos)
            obj = (2.0 if p.has_flag or (snap.mode == "invasion" and snap.inv_core_carrier == k) else
                   1.5 if snap.hill is not None and dist(b.pos, snap.hill) < max(snap.hill_r, 1.0) else
                   1.3 if own is not None and dist(b.pos, own.home) < 3.3 else 1.0)
            if air:                              # an aircraft's bolts and bombs splash: men bunched up go first
                obj *= 1.0 + 0.15 * sum(1 for j in seen if j != k and dist(s.per.beliefs[j].pos, b.pos) < 4.0)
            sc = vehicles.target_score(
                s.game, kind, gun, seat, vehicles.kind_of(pv["kind"]) if pv is not None else None,
                killer=p.weapon in VEHICLE_KILLERS, objective=obj,
                off=abs(wrap(math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x) - head)) if fwd_gun else None,
                up=math.atan2(b.pos.z - me.pos.z, max((b.pos - me.pos).flat(), 0.1)), moving=b.vel.flat(), d=d,
                in_ram=d < 18.0 and p.vehicle == -1, ground_ok=ground_ok) - 1e-4 * d
            if rocket and pv is None and d < RHOG_FOOT_MIN:
                sc = 0.0                             # (custom: a rocket at a man this close splashes the Warthog)
            if hog and sc > 0.0:
                # (custom, Nov 15, the owner) a Warthog's gun: a man on foot close in first (not the rocket gun's), else a
                # vehicle (Banshees, tanks, the lot: their score within), or a man with a vehicle killer (not the rocket
                # gun's: men on foot are its last resort), within HOG_VEHICLE_R, else the rest
                killer = p.weapon in VEHICLE_KILLERS and not rocket
                bands[k] = (sc, 0 if pv is None and d <= HOG_FOOT_R and not rocket else
                            1 if (pv is not None or killer) and d <= HOG_VEHICLE_R else 2)
            if tank and sc > 0.0:
                # (a man on foot with a gun that kills vehicles, VEHICLE_KILLERS, is ranked with the vehicles: the owner,
                # "change the one mongoose scenario", a rocket man 20 u off over a Mongoose 30 u off)
                bands[k] = (sc, 0 if pv is None and d <= TANK_FOOT_R else
                            1 if (pv is not None or p.weapon in VEHICLE_KILLERS) and d <= TANK_VEHICLE_R else 2)
            if sc > top:
                best, top = k, sc
        if bands:
            # (custom, Nov 13, the owner) a Scorpion's or Wraith's driver: a man on foot within TANK_FOOT_R first (he
            # boards it or sticks it), else a vehicle or a man with a vehicle killer within TANK_VEHICLE_R, else the best
            # of the rest; the score (target_score) within each. (custom, Nov 15) A Warthog's gun the same way (hog above)
            if tank and kind == "scorpion" and s.game == "reach":
                # (custom, Nov 24, the owner: boarders "first and foremost over anything else within a range") a Reach
                # Scorpion's men on foot within TANK_FOOT_R: the nearest of them first, whatever their scores
                near = [k for k in bands if bands[k][1] == 0]
                if near:
                    return min(near, key=lambda k: dist(me.pos, s.per.beliefs[k].pos))
            return min(bands, key=lambda k: (bands[k][1], -bands[k][0]))
        return best

    def vehicle_in_sight(s, me, snap, seen, r):
        """(custom, Nov 15) An occupied enemy vehicle within r u that this seat knows of: its crew in sight, or a sight
        line to it from here (a crew is often not yet recognised; the rocket Warthog waits for it, not men on foot)."""
        T = None
        for x in snap.vehicles:
            if (not x.get("occupied") or x.get("team") in (-1, None, me.team) or x["handle"] == me.vehicle
                    or x.get("dead")):
                continue
            at = Vec(*x["pos"])
            if dist(me.pos, at) >= r:
                continue
            if any((snap.player(k) or me).vehicle == x["handle"] for k in seen if isinstance(k, int)):
                return True
            if T is None:
                try:
                    T = s.T()
                except Exception:      # (no level data: the crews in sight only)
                    T = False
            if T and T.sees(me.pos, at):
                return True
        return False

    @staticmethod
    def heading(me, v):
        """Which way the vehicle faces (its forward read; the view where the reader has none)."""
        f = v.get("fwd") if v is not None else None
        return math.atan2(f[1], f[0]) if f and math.hypot(f[0], f[1]) > 0.1 else me.yaw

    def reach_wraith_turtle(s, now, v):
        """(custom, Nov 24) Reach's campaign Wraith turtles (generic.character: vehicle_turtle): its body down
        WRAITH_TURTLE_HURT within WRAITH_HURT_S, it holds still WRAITH_TURTLE_MIN s, a fresh hit meanwhile keeping it on up
        to WRAITH_TURTLE_MAX s from its start (the owner's pick of what turtling is: "Stop, keep firing"). The snapshot's
        "left" (its body's health, 1.0 whole) or no turtle. True while turtling."""
        until = getattr(s, "wraith_turtle", (0.0, 0.0))
        left = v.get("left")
        if not isinstance(left, (int, float)) or isinstance(left, bool) or not math.isfinite(left):
            return now < until[1]
        hist = s.__dict__.setdefault("wraith_hp", [])
        if hist and hist[-1][2] != v["handle"]:
            hist.clear()                                  # (another Wraith: its own health)
        prev = hist[-1][1] if hist else left
        hist.append((now, left, v["handle"]))
        while now - hist[0][0] > WRAITH_HURT_S:
            hist.pop(0)
        if now < until[1]:
            if left < prev - 0.005:                       # hit again while turtling
                s.wraith_turtle = (until[0], max(until[1], min(until[0] + WRAITH_TURTLE_MAX, now + WRAITH_TURTLE_MIN)))
            return True
        if max(h[1] for h in hist) - left >= WRAITH_TURTLE_HURT:
            s.wraith_turtle = (now, now + WRAITH_TURTLE_MIN)
            hist[:] = [hist[-1]]                          # (the next turtle takes a fresh WRAITH_TURTLE_HURT)
            return True
        return False

    def mongoose_bail(s, now, me, snap):
        """(custom, Nov 25, the owner) Why this bot, on a Mongoose, gets off now (MONGOOSE_RADAR_R): "shot" (hit since it
        got on: Perception.hurt_by's hurt_at), "an enemy on radar" (an enemy it knows of within MONGOOSE_RADAR_R flat, in
        view or a tracker dot no older than MONGOOSE_BAIL_FRESH); None: ride on. Never with the objective (a flag, the
        ball, Invasion's core) or in a race."""
        if s.mongoose_exempt(me, snap):
            return None
        hurt = getattr(s.per, "hurt_at", None)
        if hurt is not None and hurt >= getattr(s, "seat_since", now) and now - hurt <= MONGOOSE_BAIL_FRESH:
            return "shot"
        return "an enemy on radar" if s.mongoose_radar(now, me, snap) else None

    @staticmethod
    def mongoose_exempt(me, snap):
        """(custom, Nov 25) Rides a Mongoose whatever is near: the objective in hand (a flag, the ball, Invasion's core) or
        a race."""
        return snap.mode == "race" or me.has_flag or getattr(snap, "inv_core_carrier", None) == me.id

    def mongoose_radar(s, now, me, snap):
        """(custom, Nov 25) An enemy this bot knows of, in view or a tracker dot no older than MONGOOSE_BAIL_FRESH, within
        MONGOOSE_RADAR_R (flat) of it."""
        for k, b in s.per.beliefs.items():
            if not isinstance(k, int) or b.source not in ("eyes", "radar") or now - b.t > MONGOOSE_BAIL_FRESH:
                continue
            p = snap.player(k)
            if p is None or not p.alive or p.team == me.team:
                continue
            if (b.pos - me.pos).flat() < MONGOOSE_RADAR_R:
                return True
        return False

    def goose_off_limits(s, now, me, snap):
        """(custom, Nov 25, the owner: "Also stop bots boarding a Mongoose while an enemy is on radar?" "Yes, add that")
        No Mongoose to get onto now (mongoose_radar, not mongoose_exempt); kept for veh_banned this tick (goose_radar)."""
        off = not s.mongoose_exempt(me, snap) and s.mongoose_radar(now, me, snap)
        s.goose_radar = (now, off)
        return off

    def goose_flee(s, now, me, snap, why):
        """(custom, Nov 27, the owner: "even now in 8v8 they just drive to the open, get hit dismount and die anyways")
        Shot or an enemy on radar on a Mongoose (mongoose_bail): True while it keeps going, False to get off now. A
        driver drives straight away from the threat at full speed (retreat_to, drive's retreat), off once out of every
        enemy's sight (none in its view goose_rules.HIDDEN_FOR s, after HIDDEN_AFTER s: behind cover), with an enemy within
        CLOSE_R, stalled (under RUN_SPEED), or after FLEE_MAX s. A passenger rides on while it runs, off with an enemy
        close, after FLEE_MAX s, or as it slows."""
        G = goose_rules
        fl = getattr(s, "goose_flight", None)
        if fl is None or fl["veh"] != me.vehicle or now - fl.get("last", now) > 1.0:
            fl = s.goose_flight = dict(veh=me.vehicle, since=now, seen_at=now, why=why)
        fl["last"] = now
        t = now - fl["since"]
        threats = [b.pos for k, b in s.per.beliefs.items()
                   if isinstance(k, int) and b.source in ("eyes", "radar", "hit") and now - b.t <= 1.0
                   and snap.player(k) is not None and snap.player(k).alive and snap.player(k).team != me.team]
        if any((q - me.pos).flat() < G.CLOSE_R for q in threats):
            fl["off"] = "an enemy close"
            return False
        if t >= G.FLEE_MAX:
            fl["off"] = "ran long enough"
            return False
        hurt = getattr(s.per, "hurt_at", None)
        if (s.per.visible_enemies() or (hurt is not None and now - hurt < G.HIDDEN_FOR)
                or any(isinstance(k, int) and b.seen and now - b.t < 0.2 for k, b in s.per.beliefs.items())):
            fl["seen_at"] = now                  # (in his sight still: seen, recognised or not, or hit)
        if t >= G.HIDDEN_AFTER and now - fl["seen_at"] >= G.HIDDEN_FOR:
            fl["off"] = "out of sight"
            return False
        speed = me.vel.flat() if me.vel is not None else 0.0
        if s.seat != "driver":
            if speed < G.RUN_SPEED:
                fl["off"] = "it slowed"
                return False
            s.note(f"mongoose: {fl['why']}, riding it out")
            return True
        if t >= G.HIDDEN_AFTER and speed < G.RUN_SPEED:
            fl["off"] = "stalled"
            return False
        threat = min(threats, key=lambda q: (q - me.pos).flat(), default=None)
        if threat is not None or fl.get("away") is None:
            fl["away"] = G.away_point(me.pos, threat if threat is not None else me.pos + Vec(-1.0, 0.0, 0.0))
        s.retreat_to, s.retreat_until = fl["away"], now + 0.3
        s.note(f"mongoose: {fl['why']}, driving away")
        return True

    def scorpion_sees_feet(s, me, foe, cam):
        """(custom, Nov 24) A shell's line from a Scorpion's camera (cam u over it) to a man's feet (Bot.feet, 0.05 u up:
        Aim.step's explosive aim) is open on the level data (Terrain.point_los "shot"); open where there is none to ask."""
        try:
            T = s.T()
            f = s.feet(foe)
            return bool(T.point_los(me.pos + Vec(0.0, 0.0, cam), Vec(f.x, f.y, f.z + 0.05), "shot"))
        except Exception:      # (no level data, a stand-in terrain: his feet, as before)
            return True

    def falcon_gun_height(s, me, at, h, goal):
        """(custom, Nov 24, the owner: "Fly above the target ... add this in along side our code") A Reach Falcon pilot's
        fighting height over its floor (goal, from air_heights; h: its height now) moved, only as far as it must, so the
        man at `at` (his chest, 0.35 u up) is inside its side guns' pitch (vehicles.FALCON_GUN_PITCH less
        FALCON_GUN_MARGIN) from the gun (vehicles.GUN_HEIGHT falcon_side_gun over the Falcon): up when he is too high
        over the gun, down when he is too steeply under it. Right under it (within 1 u flat): left as it was."""
        flat = math.hypot(at.x - me.pos.x, at.y - me.pos.y)
        if flat < 1.0:
            return goal
        down, up = vehicles.FALCON_GUN_PITCH
        m = vehicles.FALCON_GUN_MARGIN
        chest = at.z + 0.35
        lo = chest - flat * math.tan(math.radians(up - m))       # the gun this high at least: him no more than up - m over
        hi = chest + flat * math.tan(math.radians(-down - m))    # at most: him no more than -down - m under
        gun = me.pos.z - h + goal + vehicles.GUN_HEIGHT["falcon_side_gun"]
        want = min(max(gun, lo), hi) if lo <= hi else lo
        if want != gun:
            s.note("air: holding him inside the side guns' pitch")
        return goal + (want - gun)

    def reach_wraith_fight(s, now, me, v, tid, b, d, act):
        """(custom, Nov 24, the owner: "Yes, match Bungie") Reach's Wraith driver as the campaign's (HREK
        ai\\generic.character, wraith): it fights from a stop (stationary fight) in the mortar's normal combat range
        WRAITH_RANGE, drives at him from farther, charges a man or vehicle inside WRAITH_CHARGE_D at where he will be in
        WRAITH_CHARGE_LEAD s (given up past WRAITH_CHARGE_ABORT, on a miss inside WRAITH_TIGHT_D, or after
        WRAITH_CHARGE_MAX_S; no new one for WRAITH_CHARGE_EVERY s), and turtles when hurt (reach_wraith_turtle). Its view
        stays the mortar's aim (drive) but on a charge."""
        hi = WRAITH_RANGE[1]      # (its low end: the charge's, WRAITH_CHARGE_D)
        turtle = s.reach_wraith_turtle(now, v)
        c = getattr(s, "wraith_charge", None)
        to = math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x)
        if c is not None:
            missed = d < WRAITH_TIGHT_D and abs(wrap(to - s.heading(me, v))) > WRAITH_TIGHT_ANGLE
            if c[0] != tid or d > WRAITH_CHARGE_ABORT or now - c[1] > WRAITH_CHARGE_MAX_S or turtle or missed:
                s.wraith_charge, c = None, None
                s.wraith_charge_next = now + WRAITH_CHARGE_EVERY
        if c is None and not turtle and d < WRAITH_CHARGE_D and now >= getattr(s, "wraith_charge_next", 0.0):
            s.wraith_charge = c = (tid, now)
        if c is not None:
            lead = b.pos + b.vel * WRAITH_CHARGE_LEAD
            act.yaw = math.atan2(lead.y - me.pos.y, lead.x - me.pos.x)
            act.forward, act.strafe = 1.0, 0.0
            s.att = ["charge", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
            s.note("vehicle: Wraith charging him")
        elif turtle:
            act.forward = act.strafe = 0.0
            s.note("vehicle: Wraith hurt, turtling")
        else:
            act.forward, act.strafe = (1.0 if d > hi else 0.0), 0.0   # (stationary fight: in range, or closer, it stops)

    def ram_ok(s, me, v, st, snap, foe, b):
        """Run this target down (guide 17 §4.3)? A ground vehicle that rams (STRATEGY splatter), the target within 18 u: a
        man on foot with nothing that kills vehicles or, from Halo 2 on, a light vehicle ours kills head on
        (vehicles.RAM_VEHICLES). Never a man in Armor Lock: the rammer dies (Reach: REACH-CTF-04, KOTH-02, ASS-02). A
        vehicle with a gun of its own commits only with him within its nose's RAM_THETA (or on its run at him already);
        one without a gun turns onto him. Never Easy."""
        if (s.p.tier == "novice" or not st.get("splatter") or foe is None or b is None or dist(me.pos, b.pos) >= 18.0
                or snap.mode == "race"                  # (a racer keeps its line: RACE-01, no ramming)
                or (foe.equipment == "armor_lock" and foe.ability_on)):
            return False
        kind = vehicles.kind_of(v["kind"]) if v is not None else None
        if kind == "mongoose":
            # A splatter along the trip is useful; chasing a man replaces the transport job.
            off = abs(wrap(math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x) - s.heading(me, v)))
            if off >= math.radians(20.0):
                return False
        if foe.vehicle == -1:
            if foe.weapon in ANTI_VEHICLE:
                return False
        else:
            fv = next((x for x in snap.vehicles if x["handle"] == foe.vehicle), None)
            if s.game == "ce" or fv is None or vehicles.kind_of(fv["kind"]) not in vehicles.RAM_VEHICLES.get(kind, ()):
                return False
        # (custom, Nov 24, the owner: "I would like it if Warthogs almost always stayed their driving paths") a Warthog
        # rams only what is within its nose's RAM_THETA, every tick of the run: it swung off its way at a Ghost beside or
        # behind it the moment its gunner opened up on it (unarmed: any angle)
        hog = v is not None and vehicles.is_warthog(v["kind"])
        if not hog and (v is None or not vehicles.driver_armed(v) or (getattr(s, "ram", None) or (None,))[0] == foe.id):
            return True
        off = abs(wrap(math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x) - s.heading(me, v)))
        return off < math.radians(vehicles.RAM_THETA.get(kind, 15.0))

    def evade(s, now, me, v, sp, snap):
        """The move that answers the worst threat in sight (guide 17 §4.6) as (why, yaw, forward, strafe, vertical,
        pitch), or None. A man within 5 u (15 m) holding an EMP gun (Halo 3 on): full throttle away from him. A vehicle
        killer aimed at us within 40 u: out of his line (a 90 degree change beats a tracking rocket), an aircraft also
        dives. An enemy Scorpion's or Wraith's barrel within 10 degrees of us within 60 u: out of its line, an aircraft
        climbing over it. An enemy Banshee within 40 u: a Falcon or Hornet breaks off, away and down. A man in Armor
        Lock within 1.5 u: away. A man on foot who could board us, in view or a radar dot under 1 s old: away. Out of a
        line: a hover vehicle slides across it nose kept, a car turns across it. Tanks hold (they duel, and back off
        boarders in drive); a threat is answered after the tier's reaction time, by its juke trait, rolled once a
        threat (Easy never dodges)."""
        kind = vehicles.kind_of(v["kind"])
        if kind in ("scorpion", "wraith", "mantis", "elephant") or sp["move"] == "none":
            return None
        air, vtol, hover = sp["move"] == "air", bool(sp.get("vtol")) or kind == "hornet", sp["move"] == "hover"
        head = s.heading(me, v)
        hog = vehicles.is_warthog(v["kind"])
        first, roll = s.__dict__.setdefault("threat_first", {}), s.__dict__.setdefault("threat_roll", {})
        live, best = set(), None
        for p in snap.players:
            bel = s.per.beliefs.get(p.id)
            if p.team == me.team or not p.alive or bel is None:
                continue
            q = p.pos if bel.seen else bel.pos            # (a radar dot: where it showed him)
            d = dist(me.pos, q)
            # a man on foot close enough to board us (guide 17 §4.1 boarding_alert_radius: 6 m, 2 u; 10 m, 3.3 u, for a
            # hovering aircraft; 18 TIER-VEH-07), never the man we are running down; behind the seat he is often only
            # on the radar (§4.6: "Accelerate and turn away ... a vehicle moving at full speed cannot be boarded"). An
            # aircraft only hovering: a Banshee's attack run passes low over its man faster than he runs
            board = (p.vehicle == -1 and d < (3.3 if air else 2.0) and not (air and me.vel.flat() > 3.0)
                     and p.id != (getattr(s, "ram", None) or (None,))[0] and now >= getattr(s, "no_flee_until", 0.0))
            if not bel.seen and not (board and bel.source == "radar" and now - bel.t < 1.0):
                continue
            away = math.atan2(me.pos.y - q.y, me.pos.x - q.x)          # his line to us
            aimed = abs(wrap(p.yaw - away))
            pv = next((x for x in snap.vehicles if x["handle"] == p.vehicle), None) if p.vehicle != -1 else None
            pk = vehicles.kind_of(pv["kind"]) if pv is not None else None
            # out of his line, across it on our side of it: a car turns that way, a hover vehicle slides that way nose
            # kept (strafe is to the left)
            md = away + (math.pi / 2 if wrap(head - away) > 0 else -math.pi / 2)
            out = (head, math.cos(md - head), math.sin(md - head)) if hover else (md, 1.0, 0.0)
            m = None
            if board:
                m = (3, "away from a boarder", away if air else s.open_way(me, away), 1.0, 0.0, None, None)
            elif p.vehicle == -1 and p.weapon in EMP_GUNS and s.game in EMP_GAMES and d < 5.0:
                m = (3, f"away from the {p.weapon}", away, 1.0, 0.0, None, None)
            elif p.vehicle == -1 and p.equipment == "armor_lock" and p.ability_on and d < 1.5:
                m = (3, "away from Armor Lock", away, 1.0, 0.0, None, None)
            elif p.vehicle == -1 and p.weapon in VEHICLE_KILLERS and d < 40.0 and aimed < 0.12:
                m = (2, f"out of a {p.weapon}'s line", *out, -1.0 if vtol else None, -0.35 if air and not vtol else None)
            elif pk in ("scorpion", "wraith") and not p.gunner_seat and d < 60.0 and aimed < math.radians(10.0):
                m = ((2, f"over a {pk}'s barrel", head, 1.0, 0.0, 1.0 if vtol else None, None if vtol else 0.45) if air
                     else (2, f"out of a {pk}'s line", *out, None, None))
            elif pk == "banshee" and vtol and d < 40.0:
                m = (1, "breaking off from a Banshee", away, 1.0, 0.0, -1.0, None)
            if m is None or (hog and not board):
                # (custom, Nov 24, the owner: Warthogs "almost always stayed their driving paths") a Warthog breaks off its
                # way only from a boarder: a rocket or laser pointed its way (not fired) turned it 90 degrees every 1.2 s
                continue
            key = (p.id, m[1])
            live.add(key)
            t0 = first.setdefault(key, now)
            if now - t0 < s.p.reaction or not roll.setdefault(key, s.rng.random() < s.p.juke):
                continue
            if best is None or (m[0], -d) > (best[0], -best[-1]):
                best = (*m, d)
        for key in [k for k in first if k not in live]:      # a threat gone: the next one is noticed and rolled anew
            first.pop(key, None)
            roll.pop(key, None)
        return None if best is None else best[1:-1]

    # --- vehicles (v2: every kind in brain/vehicles.py, by seat)
    def rider_look(s, now, dt, me, v):
        """A gunner or passenger with nobody in sight looks for someone, as people in a seat do: toward the last place it
        knew a man (8 s), else across its gun's side (a side gun) or all round, 90 degrees a second. The yaw to send."""
        bel = [(b.t, b.pos) for k, b in s.per.beliefs.items()
               if isinstance(k, int) and now - b.t < 8.0 and dist(me.pos, b.pos) < 45.0]
        side = 1 if me.turret.endswith("left") else -1 if me.turret.endswith("right") else 0
        f = v.get("fwd")
        if bel:
            want = angles_to(eye(me), max(bel, key=lambda x: x[0])[1])[0]
            s.att = ["scan", "last seen", round(me.pos.x, 1), round(me.pos.y, 1)]
        elif side and f and math.hypot(f[0], f[1]) > 0.1:
            want = math.atan2(f[1], f[0]) + side * (math.pi / 2 + 0.8 * math.sin(now * 0.8))
            s.att = ["scan", "gun side", round(me.pos.x, 1), round(me.pos.y, 1)]
        else:
            want = me.yaw + 1.0
            s.att = ["scan", "all round", round(me.pos.x, 1), round(me.pos.y, 1)]
        d = wrap(want - me.yaw)
        return me.yaw + max(-1.6 * dt, min(1.6 * dt, d))

    def crew_coming(s, now, me, v, sp, snap, seen):
        """Guide 17 4.5 (a transport driver waits at the pickup until its riders are in or 8 s pass) and the player: just
        in at the wheel with a seat free, wait while a teammate on foot, person or bot, runs to it from within 8 u (8 s
        at most), or stands at its door (3 s: a look whether he gets in). Never with an objective aboard or a carrier to
        fetch, never once shot since getting in or with an enemy in sight inside 20 u; nobody near: off at once."""
        t = now - s.seat_since
        ids, t_call = getattr(s, "called_aboard", {}).get(me.vehicle, ((), -99.0))
        air = sp is not None and sp["move"] == "air"
        # (a transport aircraft's gunners are called from farther, director.AIR_CALL: it waits for them longer)
        called = set(ids) if now - t_call < (12.0 if air else 6.0) else set()   # (director.rider_calls' call)
        if sp is None or len(sp["seats"]) < 2 or v.get("riders", 0) >= len(sp["seats"]) or (t > 8.0 and not called):
            return False
        if me.has_flag or s.order.role == "ferry" or me.shield + me.health < getattr(s, "seat_vitals", 2.0) - 0.05:
            return False
        if any(dist(me.pos, s.per.beliefs[k].pos) < 20.0 for k in seen):
            return False
        vp = Vec(*v["pos"])
        for p in snap.players:
            if p.team != me.team or p.id == me.id or not p.alive or p.vehicle != -1:
                continue
            d = dist(p.pos, vp)
            if d < 3.0 and t < 3.0:
                return True                          # at its door
            if p.id in called and d < CALLED_WAIT_R * (2.0 if air else 1.0):
                return True                          # called aboard and on his way (the driver flagged him down)
            if 0.1 < d < 8.0 and ((vp.x - p.pos.x) * p.vel.x + (vp.y - p.pos.y) * p.vel.y) / d > 1.0:
                return True                          # running to it
            if air and not p.is_bot and d < 8.0 and t < 8.0:
                # a person beside the aircraft it just took: a look whether they take a gun (live Spire 20261106-225937,
                # 507 s: a bot pilot left 0.3 s after boarding, the player standing 5 u off, its guns empty)
                return True
        return False

    def hold_for_crew(s, now, me, act, air):
        """Stopped for crew to get in (crew_coming, a called gunner, a pickup). An aircraft sets down where it is: no
        throttle, nose level, a Falcon's lift down, and air_guard's landing rules (no pull-up off the floors near it).
        Live Spire 20261105-143525, 1031-1040 s: a Falcon waiting for the teammate called to its gun hovered 5-7 u over
        him as he walked under it (the floors rule climbed it off the ground by the spire's foot), and he never got in.
        Its take-off afterwards starts again from the ground (air_guard: air_held)."""
        act.forward = act.strafe = 0.0
        # waiting is not being stuck: the stuck clock starts again when the wait ends (drive). Kept running, a pilot's 6 s
        # of waiting read as stuck on the ground the moment its gunner got in, and it got out (live Spire 20261106-225937,
        # 498.8 s: the player took the Falcon's gun, its bot pilot held Use and left)
        s.drive_pos, s.drive_since = me.pos, now
        if air:
            act.pitch, act.vertical = 0.0, -1.0
            s.landing, s.air_dest, s.air_held = True, me.pos, now

    def drive(s, now, dt, me, snap, act, nav):
        """In a vehicle. Its seat: from who was in it when this bot got in (empty: the driver's seat, the door it walked
        up to; one in: the gun where the vehicle has one; else a passenger seat; a turret's only seat is its gun).
        A gunner or passenger aims and fires and never steers, and gets out once nobody drives. The driver steers by
        facing: a Ghost, Scorpion or Banshee shoot where they face; a Warthog's driver circles the fight at range so
        its gunner works, and waits a few seconds for a gunner the director called; a pilot holds height over the
        ground. A ferry order (the director: pick up our flag carrier) drives to him, then to where he scores."""
        if not all(math.isfinite(c) for c in (me.pos.x, me.pos.y, me.pos.z)):
            return                                # (no place read this tick: Spire, live, a tick failed on it)
        v = next((x for x in snap.vehicles if x["handle"] == me.vehicle), None)
        sp = vehicles.spec(v["kind"]) if v else None
        # the Scorpion's turn cap, settled shots and chest aim: Reach's fixed Legendary and Demon; Halo 4's every fixed tier
        # (custom, Nov 8: its Blood Crash tank driver, a Heroic, swung its view 150 / 709 deg/s at p90 / p99, the turret
        # far behind). Scaling keeps its own aim
        scorpion = (v is not None and vehicles.kind_of(v["kind"]) == "scorpion" and s.p.extra is None
                    and (s.game == "h4" or (s.game == "reach" and profiles.fixed_high(s.p))))
        s.scorpion_turn = scorpion and getattr(s, "seat_for", None) == me.vehicle and s.seat == "driver"
        previous_settle = getattr(s, "scorpion_settle", None)
        s.scorpion_settle = None
        s.veh_kind = vehicles.kind_of(v["kind"]) if v else None        # (air_pass: only a Banshee has its bomb)
        if now < getattr(s, "exit_until", 0.0):   # getting out: Use held (a one-tick press never left a Reach Warthog:
            act.action, act.fire = True, False    # a driver sat wedged 200 s with the throttle down, Boneyard)
            act.forward = act.strafe = 0.0
            return
        if now < getattr(s, "reverse_until", 0.0):   # backing off what it ran into
            act.forward, act.strafe, act.yaw, act.fire = -1.0, 0.0, s.reverse_yaw, False
            return
        if getattr(s, "seat_for", None) != me.vehicle:          # just got in
            s.seat_for, s.seat_since, s.exit_tries, s.still_at = me.vehicle, now, 0, None
            s.veh_try = None                             # (dud_check: it got in)
            s.rod = None                                 # (a Banshee is got into on its cannons)
            s.bomb_sel = None                            # (custom, Nov 25: so its bomb is selected again, fuel_rod)
            s.seat_vitals = me.shield + me.health        # (crew_coming: shot since getting in)
            inside = getattr(s, "enter_riders", 0)
            # where botcore seats a bot by the seat it asks for (Halo 4 / H2A by the seat's own flags, native/h4f.cpp
            # f_board; Reach by its index), that is its seat. Told by the riders inside, the first one into a Warthog's
            # passenger seat "drove" it from there and one at the wheel behind a gunner only aimed: nobody steered (H2A
            # Bloodline: Warthog "drivers" at a median 0.00 u/s with the throttle down, two "gunners" in one Warthog
            # and nobody at the wheel)
            asked = getattr(s, "enter_want", None)
            by_ask = asked in ("driver", "passenger") and s.map["name"].startswith(("h2a_", "h4_", "reach_"))
            # (where its guns ride on it as vehicles of their own, Reach's, a seat that is not one of them is a passenger's:
            # a Falcon's troop seat read as its gun)
            s.seat = ("gunner" if (sp and sp["move"] == "none") or me.gunner_seat else asked if by_ask else
                      "driver" if inside == 0 else
                      "passenger" if v is not None and v.get("turrets") else
                      "gunner" if sp and "gunner" in sp["seats"][1:] and inside == 1 else "passenger")
            # the team's pick for a role (director.crew_orders): it works the vehicle where the fights and the objective
            # are, never getting out at the end of a trip A tank too
            s.crew_ride = me.vehicle if s.seat == "driver" and (
                s.order.role == "drive" and (v is None or vehicles.kind_of(v["kind"]) != "mongoose")
                or (v is not None and vehicles.kind_of(v["kind"]) in vehicles.TANKS)) else None
            if s.crew_ride is not None:
                s.drive_to = s.patrol_point(me)
        s.scorpion_turn = scorpion and s.seat == "driver"
        if s.seat == "driver":
            AT_WHEEL[me.vehicle] = (me.id, now)  # (upstream 0.3.0, build 20261114-2230: at_wheel, its gunner stays)
        seen = s.per.visible_enemies()
        s.air_snap = snap                        # (custom, Nov 19: air_away's teammates)
        bt = getattr(s, "board_try", None)
        if (bt is not None and bt[0] == me.vehicle and now - bt[1] < 15.0
                and any(p.vehicle == me.vehicle and p.alive and p.team != me.team for p in snap.players)):
            # on an enemy's vehicle we boarded (board_check): beat its driver out (and plant a grenade outside Reach).
            # Only the boarder: live (Boneyard 20261103-183101) every boarded driver stopped and meleed as well
            act.forward = act.strafe = 0.0
            # a press every BOARD_MELEE_EVERY (the player's); in Reach melee alone killed the driver, no grenade
            act.fire, act.melee = False, int(now / (BOARD_MELEE_EVERY / 2)) % 2 == 0
            if now - s.seat_since > 1.0 and getattr(s, "board_nade", None) != me.vehicle and s.game != "reach":
                act.grenade, s.board_nade = True, me.vehicle
            s.note("vehicle: aboard theirs, beating it")
            return
        why = s.mongoose_bail(now, me, snap) if v is not None and vehicles.kind_of(v["kind"]) == "mongoose" else None
        fl = getattr(s, "goose_flight", None)
        if (why is None and fl is not None and fl["veh"] == me.vehicle and now - fl.get("last", -9.0) < 1.0
                and v is not None and vehicles.kind_of(v["kind"]) == "mongoose" and not s.mongoose_exempt(me, snap)):
            why = fl["why"]                      # (custom, Nov 27) a drive away under way runs to its end: off after it
        if why is not None and s.goose_flee(now, me, snap, why):
            why = None                           # (custom, Nov 27) away from him first (goose_flee), then off
        elif why is not None:
            why = why + (f" ({s.goose_flight['off']})" if getattr(s, "goose_flight", None) and
                         s.goose_flight.get("off") else "")
            s.goose_flight = None
        if why is not None:
            # (custom, Nov 25, the owner: "They drive until an enemy is on radar, or as soon as they get shot and
            # dismount") off, Use held as every get-out, and on foot: no Mongoose (nor any vehicle) for MONGOOSE_RETRY s
            act.action, act.fire = True, False
            act.forward = act.strafe = 0.0
            s.exit_until = now + (0.8 if s.map["name"].startswith(("reach_", "h3_", "odst_", "h4_", "h2a_")) else 0.1)
            s.vehicle_retry_at = max(getattr(s, "vehicle_retry_at", 0.0), now + MONGOOSE_RETRY)
            trip = getattr(s, "mongoose_trip", None)
            if trip is not None:
                trip["done"] = trip["done"] or why
            s.vjob, s.crew_ride = "dismount", None
            if s.order.role in ("drive", "ferry", "ride"):
                s.order = Order("free")
            s.goal, s.next_decide, s.vehicle_until = ("roam", None), now, now
            s.note(f"mongoose: {why}, off and on foot")
            return
        if s.seat == "driver" and v is not None and not s.may_drive(v, snap):
            # (custom: a Demon at a Warthog's or a Mongoose's wheel, a hijack's or a seat it was put in: out, it rides
            # their guns; may_drive)
            act.action, act.fire = True, False
            act.forward = act.strafe = 0.0
            # (Use held, as every get-out: a one-tick press did not leave a Reach Warthog)
            s.exit_until = now + (0.8 if s.map["name"].startswith(("reach_", "h3_", "odst_", "h4_", "h2a_")) else 0.1)
            s.vehicle_retry_at = now + 20.0
            s.note("vehicle: Ghost nearly gone, out" if s.ghost_spent(v) else "vehicle: Demon does not drive this, out")
            return
        if s.seat != "driver" and v is not None and not s.seat_ok(v, s.seat, me.has_flag):
            # (custom, Nov 24, the owner) a Demon, Noble or Mythic in a seat it does not take (seat_ok: a Rocket Warthog's
            # gun, a Warthog's or a Mongoose's passenger seat without the objective, or the objective scored or dropped
            # on the way): out, Use held as every get-out
            act.action, act.fire = True, False
            act.forward = act.strafe = 0.0
            s.exit_until = now + (0.8 if s.map["name"].startswith(("reach_", "h3_", "odst_", "h4_", "h2a_")) else 0.1)
            s.vehicle_retry_at = now + 20.0
            s.note(f"vehicle: Demon rules, no {s.seat} seat in this {vehicles.kind_of(v['kind'])}, out")
            return
        if s.seat != "driver":
            if s.order.role == "give_seat":      # our objective holder needs this seat (director): out
                act.action, act.fire = int(now * 6) % 2 == 0, False
                act.forward = act.strafe = 0.0
                return
            if (s.order.role == "drive" and s.order.target not in (None, -1, me.vehicle)
                    and any(x["handle"] == s.order.target and not x.get("occupied") for x in snap.vehicles)):
                # (custom, Nov 8) a fixed Legendary or Demon on a gun or in a passenger seat called to drive an empty power
                # vehicle (director.crew_orders): out, Use held as every get-out, then on foot to it (decide)
                act.action, act.fire = True, False
                act.forward = act.strafe = 0.0
                s.exit_until = now + (0.8 if s.map["name"].startswith(("reach_", "h3_", "odst_", "h4_", "h2a_")) else 0.1)
                s.note("vehicle: out for the power vehicle")
                return
            if s.boarded_by(me, snap) is not None:
                # (custom, Nov 20) an enemy in our vehicle (he boarded it): no gun reaches him from here, out and fight him
                act.action, act.fire = True, False
                act.forward = act.strafe = 0.0
                s.exit_until = now + (0.8 if s.map["name"].startswith(("reach_", "h3_", "odst_", "h4_", "h2a_")) else 0.1)
                s.vehicle_retry_at = max(getattr(s, "vehicle_retry_at", 0.0), now + 5.0)
                s.note("vehicle: boarded by an enemy, out to fight him")
                return
            gunner, fire, aimed = s.seat == "gunner", False, False
            tid = s.crew_target(me, snap, v, seen, own=gunner)
            if tid is not None and (gunner or not me.has_flag):
                aimed = True
                # a gunner shoots the seat's gun (its lead and aim point: vehicles.gunner_gun); a passenger his own gun at
                # the man the crew's gun is on, and not at all while he carries the objective (guide 17 §4.5)
                b = s.per.beliefs[tid]
                gun = vehicles.gunner_gun(v, me.turret) if gunner and v is not None else None
                aim_at = s.weak_point(me, tid, b, snap, vehicles.seat_gun(vehicles.kind_of(v["kind"]), "gunner")) \
                    if gunner and v is not None else b.pos
                h = vehicles.gun_height(me.turret, vehicles.kind_of(v["kind"]) if v is not None else None) if gunner else None
                origin = me.turret_origin if gunner else None
                if origin is None and h is not None:
                    origin = me.pos + Vec(0, 0, h)
                tp = None
                if s.game == "h4" and v is not None:
                    # (custom: Halo 4, every tier on a gun or a passenger seat: the real point on him, a rider's head or
                    # chest or his vehicle's body for a gun Warthog's cannon, and the passenger's own eye; the gunner's
                    # pivot as before. h4_aim_point / h4_origin)
                    seat_gun = vehicles.seat_gun(vehicles.kind_of(v["kind"]), "gunner") if gunner else me.weapon
                    tp = h4_aim_point(snap.player(tid), snap, seat_gun if seat_gun in H4_BODY_GUNS else (gun or me.weapon),
                                      False, me)
                    if not gunner:
                        origin = h4_origin(me, snap, "passenger")
                        if origin is None:
                            tp = None        # (a seat not captured, the Mongoose's: the generic pair, not one real end)
                    elif origin is None:
                        tp = None
                    if tp is not None:
                        aim_at = tp
                # (custom, Nov 25) a Reach Falcon side gun's round is led at its own 100 u/s (vehicles.FALCON_GUN_SPEED).
                # Legendary's and Demon's protected aim leads nothing (lead 0, right for a hitscan gun): on this gun only
                # they are locked on, led, as the Demon chaingun (the owner, asked: "Yes, this gun only")
                side_gun = gunner and s.game == "reach" and "falcon_side_gun" in (getattr(me, "turret", "") or "")
                side_lock = side_gun and (profiles.protected_aim(s.p) or profiles.fixed_demon(s.p))
                locked = gunner and (s.hog_gun_lock(v, me) or side_lock)
                if locked:
                    # (custom, Nov 18) Demon and Mythic on a Warthog's chaingun or Gauss: dead on his chest (aim_at, Halo 4's
                    # real point tp) every tick, led (Aim.lock)
                    chest = tp if tp is not None else aim_at + Vec(0, 0, aim_height(False, crouched(snap.player(tid))))
                    act.yaw, act.pitch = s.aim.lock(me, tid, chest, b.vel, origin=origin, gun=gun,
                                                    shot_speed=vehicles.FALCON_GUN_SPEED if side_gun else None)
                else:
                    act.yaw, act.pitch = s.aim.step(now, dt, me, tid, aim_at, b.vel, False, gun=gun,
                                                    origin=origin, target_point=tp,
                                                    crouched=crouched(snap.player(tid)), protected=profiles.fixed_high(s.p),
                                                    shot_speed=vehicles.FALCON_GUN_SPEED if side_gun else None)
                # a mounted gun is held down while it tracks, as people spray a turret: 2.5 times the hand gun's window,
                # 4 times once firing (live: a Falcon gunner 0.4 deg off a man 16 u away fired on 34% of its ticks by
                # the hand gun's window). Locked: the angles it sends are the goal
                fire = (s.aim.on_target(me, aim_at, act.yaw, act.pitch) if locked else
                        s.aim.on_target(me, aim_at, slack=(4.0 if getattr(s, "seat_fire", False) else 2.5) if gunner else 1.0))
                s.att = ["aim", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
                if gunner:
                    s.spin_on = (tid, now)               # (custom, Nov 18) the man the gun was on (the spin below)
            elif gunner and v is not None and vehicles.kind_of(v["kind"]) == "warthog":
                # a chaingun spins up (5 to 15 rounds a second over its first second, Reach's tag: guide 17 §4.4): a man
                # who just went out of sight is expected back, so it stays spun up on where he went for 2 s
                k = s.spin_target(now, me, snap)
                if k is not None:
                    q = s.per.beliefs[k]
                    act.yaw, act.pitch = s.aim.step(now, dt, me, None, q.pos, Vec(), False,
                                                    gun="assault_rifle", origin=me.turret_origin,
                                                    protected=me.turret_origin is not None and profiles.fixed_high(s.p))
                    aimed = True
                    # (custom, Nov 18) only with the gun on where he went, as the aim's own trigger window
                    fire = s.aim.on_target(me, q.pos, slack=SPIN_SLACK)
                    s.att = ["spin", k, round(q.pos.x, 1), round(q.pos.y, 1)]
            if not aimed and v is not None and not me.has_flag:
                act.yaw = s.rider_look(now, dt, me, v)     # nobody in sight: look for him (a carrier rides it out)
            if gunner and s.game == "reach" and "chaingun" in (getattr(me, "turret", "") or ""):
                fire = s.chaingun_heat(dt, fire)
            if gunner and s.game == "reach" and "falcon_side_gun" in (getattr(me, "turret", "") or ""):
                fire = s.falcon_gun_fire(now, me, tid, fire)
            act.fire = s.seat_fire = fire
            act.forward = act.strafe = 0.0
            # taken there (a taxi, director.vehicle_jobs): a runner out by their flag, a passenger by his objective, as
            # people hop off at the fight they rode to. (custom, Nov 14) Never on a board order: its point is where the
            # vehicle stood, so a carrier just in was 'home' a second later, out, told to board, in again (live Tempest
            # 20261113: a Demon bomb carrier out of a Warthog's passenger seat 11 times in 90 s at one spot)
            if (me.has_flag and s.order.role != "board" and s.order.point is not None
                    and (me.pos - s.order.point).flat() < 5.0 and now - s.seat_since > 1.0):
                act.action, act.fire = True, False   # ferried home: out on our stand to score
                s.note("vehicle: home with the flag, out")
                return
            goal = s.objective_point(me) if s.order.point is not None and not me.has_flag else None
            # (never out of an aircraft in the air: live Spire 20261106-185412 at 965 s, a Falcon gunner by his post got
            # out 20 u up; the pilot sets down, then he goes)
            aloft = (v is not None and (vehicles.spec(v["kind"]) or {}).get("move") == "air"
                     and s.T().height_over(me.pos.x, me.pos.y, me.pos.z) > LANDED_OUT_H)
            if (goal is not None and now - s.seat_since > 1.5 and (me.pos - goal).flat() < RIDE_OUT_R and snap.mode != "race"
                    and not aloft
                    and (s.order.role == "runner" or (not gunner and s.order.role in ("escort", "mid", "hunter")))):
                act.action, act.fire = True, False
                s.note("vehicle: there, out")
                return
            # nobody drives: get out. Alone in it, or still 5 s with no person aboard (a gunner and a passenger sat in a
            # Warthog with nobody at the wheel to the end, H2A Bloodline; a person may have parked to fight). A gunner
            # with a man to shoot keeps shooting first
            at = getattr(s, "still_at", None)
            if at is None or dist(me.pos, at) > 1.5:
                s.still_at, s.still_since = me.pos, now
            parked = now - s.still_since > 5.0 and not (gunner and tid is not None) and not aloft and \
                not any(p.vehicle == me.vehicle and not p.is_bot and p.alive for p in snap.players)   # (a hover is no park)
            if gunner and parked and s.at_wheel(now, me, snap):
                parked = False   # (upstream 0.3.0, build 20261114-2230) a gunner stays while somebody is at the wheel,
                                 # parked or not (his Nov 14: gunners jumped out with the driver still in)
            if v is not None and (v.get("riders", 0) <= 1 or parked) and sp and sp["move"] != "none" and now - s.seat_since > 4.0:
                act.action, act.fire = True, False
                # (custom, Nov 15) not straight back in: a ride order or the vehicle run put it in again a second later,
                # out once more 5 s on (live Forge World 20261115-051122: a Demon in and out of the rocket Warthog at
                # its spawn 10 times, its gun drooping at each get-in; over 100 such loops in three matches). Off this
                # vehicle PARKED_BAN s, until someone gets in or it is driven off (veh_banned)
                s.__dict__.setdefault("parked_ban", {})[v["handle"]] = (now + PARKED_BAN, Vec(*v["pos"]),
                                                                       max(0, v.get("riders", 0) - 1))
            return
        r = getattr(s, "ram", None)              # a run at a man (ram_ok): over when he is dead or after 6 s
        if r is not None:
            f = snap.player(r[0])
            if f is None or not f.alive or now - r[1] > 6.0:
                if f is not None and not f.alive and now - r[1] < 6.0 and dist(me.pos, f.pos) < 4.0:
                    # never stop beside the kill: on at full throttle 1.5 s (guide 17 §4.3 post_hit)
                    s.through_until, s.through_yaw = now + 1.5, s.heading(me, v)
                s.ram = None
        if now < getattr(s, "through_until", 0.0):   # a run that hit or missed: on through, then look again
            act.yaw, act.forward, act.strafe, act.fire = s.through_yaw, 1.0, 0.0, False
            s.att = ["through", None, round(me.pos.x, 1), round(me.pos.y, 1)]
            return
        if now >= getattr(s, "evade_until", 0.0) and v is not None and sp is not None:
            last = getattr(s, "evade_mv", None)
            if (last is not None and last[0] == "away from a boarder" and getattr(s, "evade_from", None) is not None
                    and now - s.evade_until < 0.5 and dist(me.pos, s.evade_from) < FLEE_PROGRESS):
                # the last flee got nowhere (a wall, a corner by the bases: live Avalanche 064500, 216 s of ground
                # stalls fleeing boarders): no flee for FLEE_REST s, the boarder is fought or run down instead
                s.no_flee_until, s.evade_mv = now + FLEE_REST, None
                s.note("vehicle: cannot get away from the boarder, fighting")
            mv = s.evade(now, me, v, sp, snap)
            if mv is not None:                   # held 1.2 s: one clean break, not a twitch every tick
                s.evade_until, s.evade_mv, s.evade_from = now + 1.2, mv, me.pos
                s.note("vehicle: " + mv[0])
        if now < getattr(s, "evade_until", 0.0):
            why, act.yaw, act.forward, act.strafe, vert, pitch = s.evade_mv
            if vert is not None:
                act.vertical = vert
            if pitch is not None:
                act.pitch = pitch
            act.fire = False
            s.att = ["evade", None, round(me.pos.x, 1), round(me.pos.y, 1)]
            return
        # guide 17 §4.1 "ANY -> RETREAT when ... driver_shield_down (H2/H3)": a driver sits in the open in Halo 2 and 3;
        # his shield broken with a man in view, he drives to the nearest teammate, else home, 4 s at a time (§4.6: "Move
        # toward the nearest friendly spawn or armoured friendly"). Normal and up (guide 18 2.1: Easy fights to the death)
        if (now >= getattr(s, "retreat_until", 0.0) and s.game in ("h2", "h3") and sp is not None and seen
                and sp["move"] not in ("air", "none") and me.shield <= 0.05 and not snap.shieldless
                and s.p.tactics > 0.15 and s.order.role != "ferry"):
            mates = [p.pos for p in snap.players if p.team == me.team and p.alive and p.id != me.id
                     and p.vehicle != me.vehicle]
            to = min(mates, key=lambda q: dist(me.pos, q)) if mates else s.map["flags"].get(s.team % 2)
            if to is not None and dist(me.pos, to) > 6.0:
                s.retreat_until, s.retreat_to = now + 4.0, to
                s.note("vehicle: shield down, back to " + ("a teammate" if mates else "base"))
        if now < getattr(s, "retreat_until", 0.0) and dist(me.pos, s.retreat_to) > 4.0:
            w = s.T().vnav(me.pos, s.retreat_to, **tank_ground(v, s.T())) if hasattr(s.T(), "vnav") else nav(me.pos, s.retreat_to)
            w = w if w is not None else s.retreat_to
            act.yaw, act.forward, act.strafe, act.fire = math.atan2(w.y - me.pos.y, w.x - me.pos.x), 1.0, 0.0, False
            s.att = ["retreat", None, round(w.x, 1), round(w.y, 1)]
            return
        mongoose = v is not None and vehicles.kind_of(v["kind"]) == "mongoose"
        transport_done = mongoose and getattr(s, "vjob", None) == "dismount" and snap.mode != "race"
        target = me.pos if transport_done else getattr(s, "drive_to", None) or s.roam(me)
        if transport_done:
            seen = []
        elif s.order.role == "ferry":              # pick up our carrier, then run him home
            c = snap.player(s.order.target)
            target = c.pos if c is not None and c.alive and c.vehicle != me.vehicle else (s.order.point or target)
        elif getattr(s, "vjob", None) == "getaway" and (me.pos - target).flat() < GETAWAY_PARK_R:
            # the getaway ride (director.vehicle_jobs): parked by their base, the passenger seat free, until our carrier
            # has the flag (then ferry); it stays in and does not wander off to fights
            act.forward = act.strafe = 0.0
            s.att = ["park", None, round(me.pos.x, 1), round(me.pos.y, 1)]
            s.note("vehicle: getaway, waiting for the carrier")
            return
        air = sp is not None and sp["move"] == "air"
        if (getattr(s, "vjob", None) == "pickup" and (s.order.role != "ferry" or mongoose)
                and (me.pos - target).flat() < 6.0):
            # by the teammate it came for (director.gunner_pickup): stopped for him to take the gun
            s.hold_for_crew(now, me, act, air)
            s.att = ["park", None, round(me.pos.x, 1), round(me.pos.y, 1)]
            s.note("vehicle: picking up a gunner")
            return
        wants_gunner = sp is not None and sp["gun"] == "gunner"
        # Easy uses a vehicle to get somewhere: no waiting for crew, no fight tactics (no runs, bombs, circling,
        # ramming); it drives its trip and shoots what it meets in front of it (meet, below)
        easy = s.p.tier == "novice"
        if wants_gunner and v is not None and v.get("riders", 0) == 1 and now - s.seat_since < 6.0 \
                and s.order.role in ("ride", "ferry", "driver_wait") and not easy:
            s.hold_for_crew(now, me, act, air)  # the gunner is coming (the director called one): wait for him
            return
        if v is not None and not easy and not transport_done and s.crew_coming(now, me, v, sp, snap, seen):
            s.hold_for_crew(now, me, act, air)  # a teammate is coming for a free seat: wait for him
            s.note("vehicle: waiting for crew")
            return
        st = vehicles.strategy(v["kind"]) if v is not None else dict(role="strafe", rng=(8.0, 25.0))
        gunned = wants_gunner and v is not None and bool(v.get("gunner") or v.get("riders", 0) >= 2)
        armed = v is not None and vehicles.driver_armed(v)
        # a taxi with riders for the objective (director.vehicle_jobs) drives its trip as Easy does, its gunner and its
        # own gun on whoever it meets, no circling round a fight (Avalanche, round 1: the attackers' runners spent 25%
        # of their time in vehicles and 57% of it 40-50 u from the flag, by their own base)
        trip_job = getattr(s, "vjob", None)
        transit = trip_job in ("taxi", "getaway", "pickup") and not (mongoose and trip_job == "taxi")
        meet, seen = (seen, []) if easy or transit else ([], seen)
        if seen and not armed and not gunned:
            # no gun at the wheel and none manned (a lone Warthog or Falcon, a Mongoose): it runs a man on foot down
            # when it can, else goes on with its trip: transports fight nobody (guide 17 §4.2)
            near = min(seen, key=lambda k: dist(me.pos, s.per.beliefs[k].pos))
            if air or not s.ram_ok(me, v, st, snap, snap.player(near), s.per.beliefs[near]):
                seen = []
        ctid = s.crew_target(me, snap, v, seen) if seen and gunned else None   # (the man the gun is on, or should be)
        if seen and gunned and ctid is None:
            seen = []                            # nobody worth its gun's shot: on with the trip
        f = snap.player(ctid) if ctid is not None else None
        if f is not None and f.vehicle not in (None, -1) and s.ram_ok(me, v, st, snap, f, s.per.beliefs[ctid]):
            # a light vehicle head on: a gunned Warthog runs it down too, its gunner shooting on (guide 17 H2-PUR-02 /
            # H4-PUR-01: the circle came first and it never rammed)
            gunned, seen = False, [ctid]
        room = s.bomb_room(now, me, snap) if air and st.get("role") == "air" and not seen and not easy else None
        if room is not None:
            # a player's Banshee bomb runs into Invasion phase 2's objective rooms (vehicles.AIR_ENVELOPE bombs): the
            # passes, a 3-4 s dive from ~20 u out and 10 u over the room's floor, the bomb let go ~10 u short and 4-5 u
            # over it, out, round, again every 6-8 s (air_pass: its runs; fuel_rod: the bomb, cycled to in every game
            # where the cycle is decoded)
            act.yaw, act.pitch = angles_to(eye(me), room)
            s.air_pass(now, me, "room", Belief(room, Vec(), now, True, "eyes"), room, act, v)
            s.fuel_rod(now, act)
            s.landing, s.air_dest = False, room
            s.note("air: bomb run on the objective room")
            return
        if seen and air and st.get("role") == "air" and s.game == "reach" and vehicles.air_nofly(s.base_map()):
            # (custom, Nov 19) a man in or under the map's no-fly air (vehicles.AIR_NOFLY) is no pilot's: its runs at men
            # under Boneyard's scaffolding pressed it against the box's edge
            seen = [k for k in seen if k not in s.per.beliefs or not s.in_nofly(s.per.beliefs[k].pos, floor_band=6.0)]
        if seen and air and st.get("role") == "air" and s.reach_bomber():
            # (custom, Nov 20) a man on foot under a roof is no bomber's (air_open_sky)
            seen = [k for k in seen if (snap.player(k) is not None and snap.player(k).vehicle not in (None, -1))
                    or s.air_open_sky(now, k)]
        # (custom, Nov 25) a Reach bomber's bomb ready: the nearest man in sight it can bomb now is its man, whoever
        # its run was on, and kept while he stays bombable (air_bomb_man; the filters above are for men it can't)
        bm = s.air_bomb_man(now, me, snap) if (air and st.get("role") == "air" and not easy and not transit) else None
        if bm is not None:
            run0 = getattr(s, "air_run", None)
            if run0 is not None and isinstance(run0[1], int) and run0[1] != bm:
                s.note("air: bomb ready, off his man onto the bombable one")
            s.note("air: on the bombable man")
            seen = [bm]
        s.air_bomb_on = bm      # (review, Nov 26: not computed this tick: no man for air_pass's bombable-man rules)
        if not seen and air and st.get("role") == "air" and not easy and not transit:
            keep = s.air_keep(now, me, snap)     # (custom, Nov 13) the run's man out of sight: the attack goes on
            if keep is not None:
                seen = [keep]
                s.note("air: out of sight, the run goes on")
            else:
                hunt = s.air_hunt(now, me, snap)  # (custom, Nov 19) a man the team knows of: a run at him
                if hunt is not None:
                    seen = [hunt]
                    s.note("air: on a man the team knows of")
                elif (s.reach_bomber() and s.order.role != "ferry" and not s.urgent(me, snap)
                      and s.air_seek(now, me, snap, act)):
                    return                    # (custom, Nov 20: off to where they were last known, air_seek)
                elif (s.game == "reach" and s.seat == "driver" and s.order.role != "ferry" and not s.urgent(me, snap)
                      and s.air_over_mates(me, snap, act)):
                    # (custom, Nov 19) nobody to go after: over its teammates, where the fights come, not the trip to
                    # the objective. Slayer's is Boneyard's middle, by the scaffolding its pilots sat boxed in at,
                    # "path" on 47-65% of a ride's rows in tools/banshee_sim.py
                    s.note("air: nobody to go after, over ours")
                    return
        if seen and not gunned:                  # its own gun (or none): by the vehicle's role (vehicles.STRATEGY)
            # (custom, Nov 13) a pilot keeps its run's man while he is in sight (each tick's pick flipped between men:
            # 108 of Valhalla's 174 runs ended on a new target)
            held = s.run_target(seen) if air and st.get("role") == "air" else None
            if held is None and air and st.get("role") == "air" and not easy and not transit and bm is None:
                held = s.run_hold(now, me, snap)     # (custom, Nov 17) its run's man just out of sight, another in it
                if held is not None:
                    s.note("air: on the run's man, another in sight")
            tid = held if held is not None else (s.vehicle_pick(me, v, "driver", seen, snap) if armed else None) or \
                min(seen, key=lambda k: dist(me.pos, s.per.beliefs[k].pos))
            if held is None and air and st.get("role") == "air" and not easy and s.game == "reach":
                foe0 = snap.player(tid)
                if foe0 is None or foe0.vehicle in (None, -1):
                    tid = s.air_pick(now, me, seen)   # (custom, Nov 19: a man on foot: the loneliest near one)
            if (air and st.get("role") == "air" and not easy and s.game == "reach" and isinstance(tid, int)
                    and not s.reach_bomber() and s.air_hold_off(now, me, tid, snap, act)):
                # (custom, Nov 19: their bunch on its own: held off with ours. Nov 20: not a Reach Banshee, whose bomb on
                # their bunch was the best games' opening, 3-5 kills: air_pick goes for it)
                return
            b = s.per.beliefs[tid]
            # (an explosive shot on a tank goes to its back hatch when we are behind it: weak_point)
            aim_at = s.weak_point(me, tid, b, snap, vehicles.seat_gun(vehicles.kind_of(v["kind"]), "driver")) \
                if v is not None else b.pos
            # a tank's view from its camera over the hull, a mortar lobbed (vehicles.DRIVER_VIEW: a skilled player's
            # shots)
            kind = vehicles.kind_of(v["kind"]) if v is not None else None
            cam0 = vehicles.DRIVER_VIEW.get(kind, (0.0,))[0]
            # (custom, Nov 24: a Reach Revenant past 20 u lobs by its shot's own flight, vehicles.revenant_lob; the
            # height is to where Aim.step puts an explosive's aim, his feet, from the camera)
            cam, arc = vehicles.driver_view(kind, (b.pos - me.pos).flat(), aim_at.z + 0.05 - (me.pos.z + cam0), s.game)
            aim_at = aim_at + Vec(0.0, 0.0, (b.pos - me.pos).flat() * math.tan(arc))
            foe = snap.player(tid)
            chest_shot = scorpion and foe is not None and foe.vehicle in (None, -1)
            if kind == "scorpion" and s.game == "reach" and foe is not None and foe.vehicle in (None, -1):
                # (custom, Nov 24, the owner: "Shoot at feet in all scenarios it can see their feet. Other wise shoot at
                # the chest", every tier at the wheel; Bungie's scorpion_cannon "aim at feet") his feet when the shell's
                # line from the camera reaches them, else his chest
                chest_shot = not s.scorpion_sees_feet(me, foe, cam)
            origin, tp = (me.pos + Vec(0.0, 0.0, cam) if cam else None), None
            # (custom, Nov 17, the owner: "It should try to shoot it similarly like a rocket or fuel rod. At their legs or
            # ground below them?") a Banshee's bomb, while it is selected (Bot.fuel_rod), goes at his feet like any
            # explosive (Aim.step SPLASH): the cannons' chest aim let a near miss fly on past him
            # (custom, Nov 25, the owner: "the reticle isnt aiming for their feet") a Reach Banshee's pilot, whose only
            # shot is its bomb, aims at his feet all the run, not from the bomb's selection on: live Spire
            # 20261125-183823, its view sat 0.3-0.5 u over his feet (his chest) down to the cycle press, 0.25 s
            # before the shot
            bombing = kind == "banshee" and (getattr(s, "rod", None) is not None or s.reach_bomber())
            # (custom, Nov 26, the owner: "I know how to lead can you show a bot that") a Reach bomber's aim goes where he
            # will be when the bomb lands (bomb_lead), its own lead; Aim.step's (a tier's lead, none for Legendary and
            # Demon) is not added on top
            led = s.game == "reach" and bombing and s.reach_bomber()
            if led:
                # (custom, Dec 1) his game-time speed (game_vel), not the belief's per-read one (0 or up to 2.3x)
                aim_at = s.bomb_lead(origin or eye(me), aim_at, game_vel(foe) if foe is not None else b.vel)
            if s.game == "h4" and not cam and v is not None:
                # (custom: Halo 4, every tier at the wheel of a gun (a Ghost): from the seat's view, the vehicle's camera
                # point, to the real point on him (h4_aim_point); a tank keeps its camera view (vehicles.DRIVER_VIEW))
                view = h4_origin(me, snap, "driver")
                tp = h4_aim_point(foe, snap, st.get("gun"), False, me) if view is not None else None
                if tp is not None and bombing:
                    # (his feet: Halo 4's place is H2A_FEET over the floor; a rider: his vehicle's body, an explosive's)
                    tp = (h4_aim_point(foe, snap, "fuelrod", False, me) if foe.vehicle not in (None, -1) else None) \
                        or foe.pos - Vec(0.0, 0.0, H2A_FEET - 0.05)
                if tp is not None:
                    origin, aim_at = view, tp
            elif s.game == "h4" and chest_shot:
                # (custom: Halo 4's tank at a man on foot: his real chest (h4_chest) from its camera; the generic chest,
                # his place + 0.35, is over a Halo 4 Spartan's head)
                tp = h4_aim_point(foe, snap, st.get("gun"), False, me)
                if tp is not None:
                    aim_at = tp
            # (bombing: "fuelrod" for its feet aim only; its lead stays the bomb's own speed, Reach's REACH_BOMB_SPEED,
            # else the cannons' as before)
            act.yaw, act.pitch = s.aim.step(now, dt, me, tid, aim_at, Vec() if led else b.vel, False,
                                            gun="fuelrod" if bombing else st.get("gun"),
                                            origin=origin, target_point=tp,
                                            crouched=crouched(foe), protected=profiles.fixed_high(s.p),
                                            splash_at_feet=not chest_shot,
                                            shot_speed=s.reach_shot_speed(kind) or (
                                                PROJECTILE_SPEED.get(st.get("gun"), 360.0) if bombing else None))
            s.att = ["aim", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
            d = dist(me.pos, b.pos)
            lo, hi = REVENANT_RANGE if kind == "revenant" and s.game == "reach" else st["rng"]
            passes = air and st["role"] == "air"
            if st["role"] == "charge" and not air:
                # a Chopper's guns point where it does: straight at him, the boost into him close in (the player's
                # Chopper Avalanche: heading 9 deg off his travel while firing, 6 of 7 boosts with a man 3-32 u ahead,
                # 4 of them under 6 u, held 0.6-1.2 s)
                act.forward, act.strafe = (1.0 if d > 3.0 else 0.7), 0.0
                s.ram_boost(now, me, v, b, act)
                s.att = ["charge", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
            elif passes:
                s.air_pass(now, me, tid, b, aim_at, act, v)    # a Banshee's attack runs: a skilled player's (air_pass)
            elif (st["role"] == "artillery" and kind == "scorpion" and s.game == "reach" and d <= TANK_FOOT_R
                  and foe is not None and foe.vehicle == -1 and s.p.tier != "novice"
                  and not (foe.equipment == "armor_lock" and foe.ability_on)):
                # (custom, Nov 24, the owner: "Change running down boarders to just prioritizing them first and foremost
                # over anything else within a range", 10 u, holding still) a man on foot within TANK_FOOT_R is its target
                # first (vehicle_pick, the nearest) and it stops to shell him (Bungie's stationary fight), no run at him
                act.forward = act.strafe = 0.0
                s.note("vehicle: a man on foot close in, holding still to shell him")
            elif (st["role"] == "artillery" and not air and d < vehicles.BOARD_D and foe is not None
                  and foe.vehicle == -1 and s.p.tier != "novice" and not (kind == "scorpion" and s.game == "reach")
                  and not (foe.equipment == "armor_lock" and foe.ability_on)):
                # (custom, Nov 20, the owner: Ascension "didnt shoot at the bot closest to him when in the scorpion and
                # got jacked") a man on foot close enough to board it: run him down (a tank is slower backing off than
                # he walks; live Boneyard 248-251.7 s, 3.9 u -> 0 at full reverse and jacked). Not one in Armor Lock (the
                # rammer dies, ram_ok); Easy backs off as before
                lead = b.pos + b.vel * min(1.0, d / 10.0)
                act.yaw = math.atan2(lead.y - me.pos.y, lead.x - me.pos.x)
                act.forward, act.strafe = 1.0, 0.0
                s.att = ["splatter", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
                s.note("vehicle: a boarder close in, running him down")
            elif st["role"] == "artillery" and kind == "wraith" and s.game == "reach":
                s.reach_wraith_fight(now, me, v, tid, b, d, act)   # (custom, Nov 24: Bungie's campaign Wraith)
            elif st["role"] == "artillery":
                # holds its range and keeps moving side on between shots; a man close enough to board it is backed
                # away from (research: Wraith and Scorpion are boarded from the flanks; the mortar faces its target)
                act.forward = -1.0 if d < vehicles.BOARD_D else -0.5 if d < lo else 1.0 if d > hi else 0.0
                act.strafe = s.strafe_dir * 0.8
            elif not air and s.ram_ok(me, v, st, snap, foe, b):
                # run him down (a man on foot with nothing that kills vehicles, a light vehicle head on): full throttle
                # at where he will be. One who sidestepped more than a vehicle's width off our nose close in is not
                # swerved into (it rolls a car, or leaves it stopped beside him): on through (guide 17 §4.3 abort)
                if (getattr(s, "ram", None) or (None,))[0] != tid:
                    # its heading error, one roll a run (guide 18 2.1 ram commit precision: Normal 20 deg, Heroic 12;
                    # Legendary as it was, none)
                    s.ram = (tid, now, math.radians((s.p.extra or {}).get("ram_err", RAM_ERR.get(s.p.tier, 0.0))) * s.rng.uniform(-1.0, 1.0))
                lead = b.pos + b.vel * min(1.0, d / 10.0)
                way, head = math.atan2(lead.y - me.pos.y, lead.x - me.pos.x) + s.ram[2], s.heading(me, v)
                if d < 5.0 and abs(wrap(way - head)) < math.pi / 2 and abs(math.sin(wrap(way - head))) * d > 1.0 \
                        and now - s.ram[1] > 0.5:
                    s.through_until, s.through_yaw = now + 1.5, head
                act.yaw = way
                act.forward, act.strafe = 1.0, 0.0
                s.att = ["splatter", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
                s.ram_boost(now, me, v, b, act, splat=True)
            else:                                # a gun run side on, in its range, never parked
                act.forward = 1.0 if d > hi else 0.5 if d > lo else -0.4
                act.strafe = s.strafe_dir * (0.8 if d <= hi else 0.4) * max(0.5, s.p.strafe)
            Ta = s.air_terrain() if air else None
            low = s.air_heights(Ta)[0] if air else AIR_LOW
            # an aircraft, or a man high over his floor: air to air at his height (straight at him), not a low run
            if (air and not passes and dist(me.pos, b.pos) > 12
                    and Ta.height_over(b.pos.x, b.pos.y, b.pos.z) < low + 1.5):
                w = Ta.fly_way(me.pos, b.pos, "low")   # the attack run: in along the low airspace, at strafing height
                if w is not None:
                    act.yaw = math.atan2(w.y - me.pos.y, w.x - me.pos.x)
                    act.pitch = max(-0.35, min(0.45, (low - Ta.height_over(me.pos.x, me.pos.y, me.pos.z)) * 0.12))
                    act.forward, s.att = 1.0, ["path", None, round(w.x, 1), round(w.y, 1)]
            if now >= s.next_strafe_flip:
                s.strafe_dir, s.next_strafe_flip = -s.strafe_dir, now + s.rng.uniform(0.5, 1.4)
            if not passes:
                aligned = armed and s.aim.on_target(me, aim_at)
                if s.scorpion_turn:
                    # Check both the view readback and the new command. The cannon may still
                    # be traversing after the view arrives, so require continuous alignment.
                    if aligned and s.aim.on_target(me, aim_at, act.yaw, act.pitch):
                        key = (me.vehicle, tid)
                        since = (previous_settle[1] if previous_settle and previous_settle[0] == key
                                 and 0 < now - previous_settle[2] <= 1.5 * dt else now)
                        s.scorpion_settle = key, since, now
                        act.fire = now - since >= vehicles.SCORPION_SETTLE
                else:
                    act.fire = aligned or (armed and dist(me.pos, b.pos) < 15)
                if st["role"] == "artillery" and s.att and s.att[0] == "splatter":
                    act.fire = False        # (custom, Nov 20: running a boarder down, no shell at point blank)
                if kind == "wraith" and s.game == "reach" and d < WRAITH_MIN_FIRE:
                    act.fire = False        # (custom, Nov 24: the campaign mortar's minimum firing range)
                if kind == "revenant" and s.game == "reach" and not REVENANT_MIN_FIRE <= d <= REVENANT_MAX_FIRE:
                    act.fire = False        # (custom, Nov 24: the campaign Revenant gun's minimum and maximum range)
            if kind == "mantis":
                s.mantis_weapons(now, me, v, snap, tid, b, aim_at, act)
        elif seen and not (v is not None and vehicles.is_warthog(v["kind"])):
            # a gunner's vehicle: circle the fight in its range, side on. (custom, Nov 14, the owner: "I dont want any
            # warthog driver to circle in a fight, just stick to their normal pathing": a Warthog drives its way on,
            # below, its gunner on the man; a light vehicle head on is still run down, above)
            tid = ctid                            # (the man its gun is on: guide 17 §4.5, the arc kept on him)
            b = s.per.beliefs[tid]
            to = math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x)
            d = dist(me.pos, b.pos)
            near_r, far_r = st["rng"]             # (vehicles.STRATEGY: a Warthog's from a skilled player's driving)
            act.yaw = to + (math.pi / 2 if s.strafe_dir > 0 else -math.pi / 2) * (1.0 if d < far_r else 0.4)
            if d < near_r:
                act.yaw = to + math.pi * 0.8 * s.strafe_dir     # too close: open the range
            act.pitch, act.forward = 0.0, 1.0
            if sp.get("vtol"):
                # a Falcon's guns hang on its sides: it hovers side on, the manned side to him, holding its range by
                # sliding toward or away from him and drifting slowly round (guide 17 §3: people hover for their
                # gunners; §4.5). Its heading is turned no more than it must be: with both sides manned, the nearer
                sides = vehicles.gun_sides(v)
                left, right = to - math.pi / 2, to + math.pi / 2       # headings that put him on our left / right
                f = v.get("fwd")
                head = math.atan2(f[1], f[0]) if f and math.hypot(f[0], f[1]) > 0.1 else me.yaw
                act.yaw = left if sides == {"left"} else right if sides == {"right"} else \
                    min((left, right), key=lambda y: abs(wrap(y - head)))
                # (custom, Nov 25) a Reach Falcon holds its side guns' range, vehicles.FALCON_GUN_RANGE
                lo, hi = vehicles.FALCON_GUN_RANGE if s.game == "reach" and vehicles.kind_of(v["kind"]) == "falcon" \
                    else st["rng"]
                toward = 1.0 if act.yaw == left else -1.0                # (strafe is to the left)
                act.strafe = toward * (0.6 if d > hi else -0.6 if d < lo else 0.0)
                act.forward = 0.35 * s.strafe_dir
                if s.game == "reach" and vehicles.kind_of(v["kind"]) == "falcon":
                    s.falcon_mark = (now, b.pos)     # (custom, Nov 24: its height keeps him in the guns' pitch, below)
            if now >= s.next_strafe_flip:
                s.strafe_dir, s.next_strafe_flip = -s.strafe_dir, now + s.rng.uniform(3.0, 6.0)
            s.att = ["circle", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
        else:
            if air:                              # the painted high airspace when there is one (tools/paint.py)
                w = s.air_terrain().fly_way(me.pos, target, "high") or target
            else:                                # the vehicle's own ground (no doors, stairs, corridors: Terrain.vnav)
                T = getattr(s, "_terrain", None)
                if T is None:
                    from .maps import terrain
                    T = s._terrain = terrain(s.map)
                # (custom, Nov 13: a tank on a tank's ground, Terrain.use_vground)
                with VLOCK:                              # (custom, Nov 23: the route and its ground together, threads)
                    w = T.vnav(me.pos, target, **tank_ground(v, T)) if hasattr(T, "vnav") else nav(me.pos, target)
                    w = w if w is not None else target       # (no route read: straight at it)
                    # as near the goal as the vehicle's ground goes: out here. Only on that ground: off it, its edge is
                    # 0.25 u away, so a Warthog wedged by it "arrived" every tick, was sent on again and never counted as
                    # stuck (H2A Bloodline: 0.35 throttle into a rock for 30 s, no reverse; drivers under 0.5 u/s 61% of
                    # the time with the throttle down). The end is vnav answering where it is, never a short step: on
                    # Spire's people's road by a wall the next point was 0.25 u on and a driver got out 39 u short
                    vg = getattr(T, "vroomy", None)
                    on_vg = vg is None or bool(vg[T._node(me.pos)])
                s.ground_end = w == me.pos and on_vg
            act.yaw = math.atan2(w.y - me.pos.y, w.x - me.pos.x)
            act.pitch, act.forward = 0.0, 1.0
            f = v.get("fwd") if v else None      # a sharp turn ahead: ease off so it turns instead of sliding wide
            if f and math.hypot(f[0], f[1]) > 0.1:
                hull = math.atan2(f[1], f[0])
                err = wrap(act.yaw - hull)
                off = abs(err)
                act.forward = 1.0 if off < 0.6 else 0.6 if off < 1.6 else 0.35
                if v is not None and vehicles.kind_of(v["kind"]) == "scorpion" and s.game == "reach" and not easy:
                    # (custom, Nov 24, the owner: Bungie's Scorpion turns) never under SCORPION_TURN_THROTTLE, and the
                    # view leads the turn (SCORPION_OVERSTEER times the error, the extra capped; never led past 1 rad
                    # off the hull, inside its forward arc, unless it is already)
                    act.forward = max(act.forward, SCORPION_TURN_THROTTLE)
                    led = min(off * SCORPION_OVERSTEER, off + SCORPION_OVERSTEER_MAX, max(off, 1.0))
                    act.yaw = hull + math.copysign(led, err)
            if v is not None and act.forward >= 1.0 and dist(me.pos, target) > TRAVEL_BOOST_FROM:
                s.travel_boost(now, me, v, act, air)
            s.att = ["path", None, round(w.x, 1), round(w.y, 1)]
            # travel shots have no cannon alignment check (Easy's tank, Halo 4, keeps them: they are its only shots)
            if meet and armed and (not s.scorpion_turn or easy):
                head = s.heading(me, v)
                act.fire = any(dist(me.pos, q.pos) < 35.0 and abs(wrap(math.atan2(q.pos.y - me.pos.y, q.pos.x - me.pos.x)
                                                                       - head)) < 0.25
                               for q in (s.per.beliefs[k] for k in meet))
        s.fuel_rod(now, act)
        h, s.landing, s.air_dest = None, False, target   # (air_dest: air_guard looks no further than it when landing)
        if air:                                  # hold its height over the floor under it (pitch up when low, down when high)
            T = s.air_terrain()
            h = T.height_over(me.pos.x, me.pos.y, me.pos.z)
            if not seen:
                # travelling: the height people fly here (learned, maps/<map>/rides.json), else over painted high air,
                # else 5 u; within 10 u of where it goes, down to land and get out (it held 5-9 u and circled its
                # destination: a Banshee 244 s within 28 u of where it got in, Spire)
                learned = getattr(T, "air_heights", None)
                # (no flying learned here: a skilled player's median height in this kind, vehicles.CLEARANCE
                # travel)
                cl = vehicles.clearance(vehicles.kind_of(v["kind"]) if v else "banshee", s.base_map())
                # (nothing learned: over this map's own buildings and hills, Terrain.air_levels, never under people's
                # travel height in this kind)
                want = learned[1] if learned else max(cl["travel"], T.air_levels()[1])
                want = max(want, cl["over"])                      # (never under his low point at speed)
                # where it goes stands higher than the floor under it (Spire's top beside its 30 u drop): in over it, 4
                # u above its level, before setting down (live match 230700: a Falcon held 4-12 u under the top's level
                # by the core 90 s, its height taken over the ground under it; "flying into spire, not on top of it")
                up = target.z - (me.pos.z - h)
                if s.urgent(me, snap):
                    want = h + (snap.inv_core.z + 6.0 - me.pos.z)   # guarding the core: 6 u over its own height
                elif up > 3.0:
                    want = max(want, up + 4.0)
                elif (dist(me.pos, target) < 10 and s.order.role != "ferry" and getattr(s, "crew_ride", None) != me.vehicle
                      and getattr(s, "vjob", None) not in ("escort", "hunt", "anti_vehicle")):   # (a job: no landing on it)
                    want, s.landing = 0.0, True                    # (setting down: air_guard looks only to it)
                act.pitch = max(-0.35, min(0.45, (want - h) * 0.12))
            if sp.get("vtol"):
                # a Falcon climbs on its vertical input: pitch and throttle left a landed one where it was (live,
                # tools/falcon_probe.py; +1 climbed it, 0 sank it, +0.5 held it). Travelling at the learned height, in a
                # fight at the strafing one, down to land by where it goes
                goal = want if not seen else s.air_heights(T)[0]
                mark = getattr(s, "falcon_mark", None)
                if seen and mark is not None and mark[0] == now:
                    goal = max(0.5, s.falcon_gun_height(me, mark[1], h, goal))   # (0 is a landing's)
                act.vertical = ((-1.0 if h > 0.3 else 0.0) if goal <= 0.0 else 1.0 if goal - h > 1.0 else
                                -1.0 if goal - h < -1.5 else 0.5)
        # get out at the destination or when stuck (rocks, walls the foot path squeezes past); a pilot only low down
        moving = getattr(s, "drive_pos", None)
        if moving is None or dist(me.pos, moving) > 1.5:
            s.drive_pos, s.drive_since = me.pos, now
        if getattr(s, "seat_at", None) is None or s.seat_at[0] != me.vehicle:
            s.seat_at, s.seat_moved = (me.vehicle, me.pos), False     # where it got in (the dud rule below; upstream
        elif not s.seat_moved and dist(me.pos, s.seat_at[1]) > 1.5:  # 0.3.0, build 20261114-1900)
            s.seat_moved = True
        spot = getattr(s, "wedge_spot", None)
        if spot is not None and dist(me.pos, spot) > 4.0:
            s.wedge_spot, s.reversed_n = None, 0       # got away from where it was wedged
        # (aircraft too, after 4 s: a Banshee sat 252 s at full throttle and climb under Spire's spire, 3% of it moving,
        # live; since air_guard backs it off: here a pilot stuck low down gets out)
        # (custom, Nov 19) a Banshee only after AIR_STUCK_OUT s, and not with an enemy seen in the last 5 s: air_guard's
        # pocket recovery gets it out first, and a pilot circling slowly over a fight is not stuck. At 4 s, in
        # tools/banshee_sim.py's Boneyard drills, pilots got out of working Banshees 46 times in 46 minutes, 0.6-2.4 u
        # over the floor, 24 times at one spot in one run
        fighting = now - max(s.per.last_seen.values(), default=-99.0) < 5.0
        stuck = now - s.drive_since > ((AIR_STUCK_OUT if not fighting else math.inf) if air else 2.5)
        if air and s.order.role != "ferry":
            # over its destination and not getting to it: give that place up after 5 s (Spire: under the spire's
            # overhang, the goal on its top 20 u above, it circled 10 s with its heading flipping, never "stuck":
            # it kept moving)
            over = (me.pos - target).flat() < 10.0 and dist(me.pos, target) >= 6.0
            s.circle_since = (getattr(s, "circle_since", None) or now) if over else None
            c = snap.inv_core
            if s.urgent(me, snap) and (me.pos - c).flat() < 18.0 and (me.pos - target).flat() < 10.0:
                # defending the core from the air: no landing; round the core 15 u out, 6 u over its height (above),
                # a sixth of a turn a leg, attack runs on whoever comes (air_pass)
                a = math.atan2(me.pos.y - c.y, me.pos.x - c.x) + math.pi / 3
                s.drive_to, s.circle_since = Vec(c.x + 15.0 * math.cos(a), c.y + 15.0 * math.sin(a), c.z), None
                return
            if over and now - s.circle_since > 5.0:
                s.drive_to, s.circle_since, s.drive_pos = s.patrol_point(me), None, None
                s.note("air: cannot get to it from here")
                return
        # (under a goal 8+ u up that its ground cannot climb to, the core on Spire's top: as near as it goes. A Warthog
        # sat 100 s under the spire, live match 220515, its driver's goal the core)
        under = not air and target.z - me.pos.z > 8.0 and (target - me.pos).flat() < 15.0
        end = (getattr(s, "ground_end", False) or under) and dist(me.pos, target) >= 6
        # (a racer drives through its gate: the next one takes over when the game counts it; out only where its ground
        # ends short of the gate, or under a gate up on a ledge: live Blood Gulch, Ghosts circled 1.8-2 u across and
        # 2.5 u under gate 3 for 30 s and more, never out)
        race_out = snap.mode == "race" and s.game != "reach" and (getattr(s, "ground_end", False) or (
            target.z - me.pos.z > 1.5 and (target - me.pos).flat() < 6.0))
        # (an aircraft sets down where there is room: within AIR_ARRIVE_R of where it goes and on its level. Spire's core
        # stands amid the top's structures, the Falcon landed 7-8 u off it, 6 u read as not there, and it circled the top
        # 140 s between the roof and the structures; live 20261107-015605)
        near = dist(me.pos, target) < 6 or (air and (me.pos - target).flat() < AIR_ARRIVE_R and abs(me.pos.z - target.z) < 4.0)
        arrived = transport_done or (((near and snap.mode != "race") or end or race_out)
                                     and s.order.role != "ferry")
        if mongoose and trip_job == "getaway" and not transport_done and not end:
            arrived = False       # reach the parking radius before waiting for the carrier
        s.ground_end = False
        # (a runner at the wheel gets out at their flag, whatever it boarded as: live Avalanche 070402, runners took a
        # Mongoose, Warthog or Wraith as the team's crew, then drove 1-3 u under the flag platform, 4 u below it, for
        # 1,100-5,000 rows each, never out: the flag was never carried in 558 s)
        working = not mongoose and ((getattr(s, "crew_ride", None) == me.vehicle and s.order.role != "runner")
                   or getattr(s, "vjob", None) in ("escort", "hunt", "anti_vehicle")
                   or (v is not None and not vehicles.taxi_ok(v["kind"])))
        # (custom, Nov 13) a Wheelman keeps any vehicle but a Mongoose at a trip's end: on to the next place (patrol)
        keep = not mongoose and profiles.wheelman(s.p) and s.order.role not in ("runner", "ferry")
        working = working or keep
        if spot is None:
            s.wheel_wedged = 0
        if arrived and working:
            # a role's vehicle: on to the next place it is needed (a way its ground does not go: anywhere else); waiting
            # where it is needed is not being stuck
            s.drive_to, arrived = s.patrol_point(me) if not end else s.roam(me), False
            s.drive_pos, s.drive_since, stuck = me.pos, now, False
        if stuck and not arrived and not air and getattr(s, "reversed_n", 0) < 2:
            # wedged: back off 1.2 s and try again (twice at a spot), then get out. (A pilot: air_guard's stall
            # recovery, every time and toward open air; this one gave up after two and pushed on at the wall:
            # Sidewinder)
            s.reversed_n = getattr(s, "reversed_n", 0) + 1
            s.wedge_spot = getattr(s, "wedge_spot", None) or me.pos
            # (custom, Nov 13) where it pushed in costs every vehicle's way from now (Terrain.vwedge): the next way on
            # went in at the same spot (a Forge World layout's Scorpions, 2.5 minutes in their own base's way in)
            Tw = s.T()
            if v is not None and hasattr(Tw, "vwedge") and Tw.vwedge(me.pos, s.heading(me, v)) is not None:
                s.note("vehicle: wedged, the way in marked for every vehicle")
            # (on the ground with the view 60 degrees to a side: a reversing Warthog swings its nose round to the view, a
            # three-point turn, and the next try the other way; straight back and on again met the same rock)
            # (custom, Nov 13) a tank backs off TANK_BACK_S with its view on its way on, so its slow hull swings round
            # to it: 1.2 s took a Scorpion 0.2 u back, its hull still on the wall, and it drove in again)
            if v is not None and vehicles.kind_of(v["kind"]) in vehicles.TANKS:
                s.reverse_until, s.reverse_yaw = now + TANK_BACK_S, act.yaw
            else:
                s.reverse_until, s.reverse_yaw = now + 1.2, me.yaw + s.strafe_dir * math.pi / 3
            s.strafe_dir = -s.strafe_dir
            s.drive_pos = None
            return
        if stuck and not arrived and v is not None and vehicles.kind_of(v["kind"]) in vehicles.TANKS and working:
            # a tank is never left while it works: wedged twice here, it takes another way
            s.drive_to, s.drive_pos, s.reversed_n, s.wedge_spot = s.roam(me), None, 0, None
            s.note("vehicle: wedged, another way (the tank is kept)")
            return
        if stuck and not arrived and keep and getattr(s, "wheel_wedged", 0) < WHEEL_WEDGED_MAX:
            # (custom, Nov 13) a Wheelman's: another way, WHEEL_WEDGED_MAX times at a spot, then out as anyone's
            s.wheel_wedged = getattr(s, "wheel_wedged", 0) + 1
            s.drive_to, s.drive_pos, s.reversed_n = s.roam(me), None, 0
            s.note("vehicle: wedged, another way (a Wheelman keeps it)")
            return
        # (a pilot gets out within a safe drop, under MAX_DROP: 1.5 u kept a Banshee bobbing over the core on Spire's
        # top, live match 220515, 200 s, never out)
        if (arrived or stuck) and (not air or (h is not None and h < 2.5)):
            if now < getattr(s, "exit_block_until", 0.0):
                # its exits did not happen here: drive on to the fight instead of sitting holding Use (live: 9 of 12
                # bot seats ended only in death; parked drivers held Use 35-64% of their seat time)
                if stuck and not air:
                    # wedged meanwhile: back off on a three-point turn, every time it sticks (live Avalanche CTF match
                    # 064500: a taxi's Warthog in the red garage 220 s, its trip's end the flag on the floor above, 4.8
                    # u off: "arrived" every tick, drive_pos cleared every tick here, so never stuck and never a
                    # reverse; Use and reverse never pressed in 224 s, two more drivers the same: 248 s of no-note
                    # stalls)
                    s.reverse_until, s.reverse_yaw = now + 1.2, me.yaw + s.strafe_dir * math.pi / 3
                    s.strafe_dir = -s.strafe_dir
                    s.drive_pos = None
                    s.note("vehicle: wedged, backing out")
                    return
                s.drive_to = s.patrol_point(me)  # (drive_pos kept: a wedged vehicle still counts as stuck)
                return
            # a try counts once a second: CE's exit plays 0.9 s in the seat, and its 9 presses meanwhile were 3 "failed"
            # tries, the 30 s block (live Blood Gulch Race: back in a Warthog by the rock 13 s later, wedged, no exit)
            if now - getattr(s, "exit_try_t", -9.0) >= 1.0:
                s.exit_tries, s.exit_try_t = getattr(s, "exit_tries", 0) + 1, now
            elif s.game in ("ce", "h2"):          # (one press a second there: the exit under way, stopped)
                act.action, act.forward, act.fire = False, 0.0, False
                return
            if s.exit_tries >= 3:                # (the third try still in the seat: 30 s of driving before the next)
                s.exit_tries, s.exit_block_until = 0, now + 30.0
            act.action, act.forward, act.fire = True, 0.0, False
            if stuck and not arrived and v is not None and not air and getattr(s, "seat_moved", True) and not keep:
                # (upstream 0.3.0, build 20261114-1900) wedged past its back-offs: a dud for everyone vehicles.DUD_FOR
                # s, so neither this bot nor a teammate gets back in to wedge it again (his live Street Sweeper Oddball
                # 20261114-172658: three of a team took turns at the wheel of a Warthog stuck at one spot, 45 s). Not
                # one that never moved since we got in (most likely a seat that does not steer: his live Blood Gulch,
                # Warthogs held at full throttle by their spawn spots, then left as duds nobody drove). (custom, Nov 24,
                # the owner: "vehicles a Wheelman is keeping exempt") never a vehicle a Wheelman keeps (keep): its
                # WHEEL_WEDGED_MAX other ways done, it gets out as before and the vehicle stays anyone's
                s.duds()[v["handle"]] = now + vehicles.DUD_FOR
                s.note("vehicle: wedged, left for everyone")
            elif stuck and not arrived and v is not None and not air and not keep:
                s.note("vehicle: never moved, not at the wheel: out")
            # held in Reach (a one-tick press did not get out) and, untested, the games after Halo 2; CE and Halo 2: a press
            s.exit_until = now + (0.8 if s.map["name"].startswith(("reach_", "h3_", "odst_", "h4_", "h2a_")) else 0.1)
            if mongoose:
                s.vehicle_retry_at = max(getattr(s, "vehicle_retry_at", 0.0), now + MONGOOSE_RETRY)
                trip = getattr(s, "mongoose_trip", None)
                if trip is not None:
                    trip["done"] = trip["done"] or ("transport stalled" if stuck else "transport destination reached")
                s.vjob, s.crew_ride = "dismount", None
                if s.order.role in ("drive", "ferry"):
                    s.order = Order("free")
                s.goal, s.next_decide, s.vehicle_until = ("roam", None), now, now
                reason = trip["done"] if trip is not None else "trip finished"
                s.note("mongoose: " + reason + ", continue on foot")
            s.reversed_n = 0
            s.drive_to = None if not stuck else target
            s.drive_pos = None
            if end or race_out:   # as far as vehicles go on this trip: on foot from here, not back to the next vehicle
                # for the same trip (live Boneyard: out 10 u from the Elite spawn twice, each time back to another one;
                # Blood Gulch Race: out under the rock's gate, its walk round to the climb 12 u off, back in a Warthog)
                s.vehicle_retry_at = max(getattr(s, "vehicle_retry_at", 0.0), now + (60.0 if race_out else 30.0))

    @staticmethod
    def nade_clear(me, at, snap):
        """No teammate (a bot or a person) within NADE_TEAM_R of where a grenade is thrown, now or where he will be in
        NADE_LOOK s at his speed: a frag's blast (equipment.NADE_BLAST, 3 u) and its roll past the aim point. Live Spire
        20261106-185412: 58 of 384 deaths had an own-team bot grenade aimed within 6 u in the 3 s before; a player died
        1.5 s after a teammate's "into the objective" aimed 1.2 u from them (that check: 3 u off the enemy's belief; the
        fight's throws: 1.5 u). Flagged: bots team killing with their grenades."""
        for p in snap.players:
            if p.team != me.team or not p.alive or p.id == me.id:
                continue
            soon = p.pos + p.vel * NADE_LOOK
            if dist(p.pos, at) < NADE_TEAM_R or dist(soon, at) < NADE_TEAM_R:
                return False
        return True

    @staticmethod
    def gun_origin(me, v):
        """Where a gunner's shot leaves (Aim.step's origin): over the place the game reads for him (his vehicle's) by
        the gun's height (vehicles.gun_height), along the vehicle by its mount (vehicles.gun_forward: Reach's Warthog
        chaingun 0.536 u behind its origin). None: neither measured (the eye, as before)."""
        h = vehicles.gun_height(me.turret, vehicles.kind_of(v["kind"]) if v is not None else None)
        origin = me.pos + Vec(0, 0, h) if h is not None else None
        back = vehicles.gun_forward(me.turret, vehicles.kind_of(v["kind"]) if v is not None else None)
        f = (v or {}).get("fwd")
        if back and f and math.hypot(f[0], f[1]) > 0.1:
            n = math.hypot(f[0], f[1])
            origin = (origin or me.pos) + Vec(f[0] / n * back, f[1] / n * back, 0.0)
        return origin

    def bomb_room(s, now, me, snap):
        """The objective room a Banshee bombs now (vehicles.AIR_ENVELOPE "bombs" for the Invasion phase), or None:
        attacking, the room with the most enemies known in it in the last 5 s, else the nearest; defending, only a room
        with enemies in it (a player's bomb runs into the phase 2 objective, for attackers and defenders alike)."""
        env = vehicles.envelope(s.map.get("name"))
        rooms = (env or {}).get("bombs", {}).get(snap.inv_phase) if snap.mode == "invasion" else None
        if not rooms:
            return None
        foes = [b.pos for k, b in s.per.beliefs.items() if isinstance(k, int) and now - b.t < 5.0]
        scored = [(sum(1 for q in foes if dist(q, Vec(*r)) < BOMB_ROOM_R), -dist(me.pos, Vec(*r)), Vec(*r)) for r in rooms]
        best = max(scored, key=lambda x: (x[0], x[1]))
        if best[0] == 0 and snap.inv_attackers != me.team:
            return None
        return best[2]

    def air_keep(s, now, me, snap):
        """(custom, Nov 13) The man a pilot's attack run is on while he is out of its sight: alive, an enemy, in its
        beliefs from the last AIR_KEEP_S (seen, heard, on radar) and within AIR_KEEP_R; else None. Its way out of the
        run and the turn back fly on him, and its guns wait for the clear line (fire_gate)."""
        run = getattr(s, "air_run", None)
        tid = run[1] if run is not None else None
        b = s.per.beliefs.get(tid) if isinstance(tid, int) else None
        p = snap.player(tid) if b is not None else None
        if p is None or not p.alive or p.team == me.team or now - b.t > AIR_KEEP_S or dist(me.pos, b.pos) > AIR_KEEP_R:
            return None
        if s.air_banned(now, tid):
            return None
        if s.reach_bomber():
            # (custom, Nov 20) not seen with its own eyes for AIR_CHASE_S of the run: let go (AIR_CHASE_S)
            ch = getattr(s, "air_chase", None)
            if ch is None or ch[0] != tid:
                ch = s.air_chase = (tid, now)
            if now - max(ch[1], s.per.last_seen.get(tid, -99.0)) > AIR_CHASE_S:
                s.__dict__.setdefault("air_ban", {})[tid] = now + AIR_BAN_S
                s.note("air: never in sight, letting him go")
                return None
        return tid

    def air_banned(s, now, tid):
        """(custom, Nov 19) Whether the unseen man tid is let go (AIR_BAN_S): his run needed air_guard's recovery in the
        last AIR_BAN_REC s (air_rec), now or before within AIR_BAN_S."""
        ban = s.__dict__.setdefault("air_ban", {})
        rec = getattr(s, "air_rec", None)
        run = getattr(s, "air_run", None)
        if rec is not None and now - rec[1] < AIR_BAN_REC and run is not None and run[1] == tid:
            ban[tid] = now + AIR_BAN_S
            s.note("air: boxed in after him, letting him go")
        b = s.per.beliefs.get(tid)
        if b is not None and any(t[1] > now and (b.pos - t[0]).flat() < s.AIR_TRAP_R and abs(b.pos.z - t[0].z) < 12.0
                                 for t in getattr(s, "air_traps", ())):
            return True                          # (in a trap of ours: air_trap_note)
        if b is not None and s.in_nofly(b.pos, floor_band=6.0):
            return True                          # (in or under the map's no-fly air: vehicles.AIR_NOFLY)
        if not s.air_open_sky(now, tid):
            return True                          # (custom, Nov 20: a Reach bomber's man under a roof)
        return ban.get(tid, 0.0) > now

    def nofly_detour(s, a, p):
        """(custom, Nov 20) Where a pilot at a goes first on its way to p when the flat line between crosses a no-fly box:
        the box corner AIR_DETOUR_PAD u out that makes the shorter way with both legs clear of it; None when the line
        is clear (or no corner clears it). tools/banshee_sim.py, Boneyard: over the top to men south of the scaffolding
        from north of it, a Demon pilot flew straight into the box (272, 88, -4) and sat there, a 417 s ride, no kill;
        letting those men go instead halved its kills."""
        if not s.nofly_across(a, p):
            return None
        best = None
        for x0, y0, x1, y1, _, _ in vehicles.air_nofly(s.base_map()):
            for cx in (x0 - AIR_DETOUR_PAD, x1 + AIR_DETOUR_PAD):
                for cy in (y0 - AIR_DETOUR_PAD, y1 + AIR_DETOUR_PAD):
                    c = Vec(cx, cy, a.z)
                    if s.nofly_across(a, c):
                        continue
                    n = (c - a).flat() + (p - c).flat()
                    if best is None or n < best[0]:
                        best = (n, c)
        return best[1] if best is not None else None

    def nofly_across(s, a, p, step=2.0):
        """(custom, Nov 20) The flat line a-p through one of the map's no-fly boxes (vehicles.AIR_NOFLY)."""
        boxes = vehicles.air_nofly(s.base_map())
        n = max(1, int((p - a).flat() / step))
        for k in range(1, n):
            x, y = a.x + (p.x - a.x) * k / n, a.y + (p.y - a.y) * k / n
            if any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1, _, _ in boxes):
                return True
        return False

    def air_line_clear(s, now, me, p):
        """(custom, Nov 20) A Reach bomber's round's line from it to the man at p (Terrain.aim_hit from its middle to
        his chest: shot_los read lines this steep blocked), rechecked every AIR_SKY_EVERY s or once he moved 1 u."""
        c = getattr(s, "air_line", None)
        if c is not None and now - c[0] < AIR_SKY_EVERY and (c[1] - p).flat() < 1.0 and (c[2] - me.pos).length() < 2.0:
            return c[3]
        T = s.air_terrain()
        if not hasattr(T, "aim_hit"):
            return True
        tgt = p + Vec(0.0, 0.0, CHEST)
        d = dist(me.pos, tgt)
        hit = T.aim_hit(me.pos, math.atan2(tgt.y - me.pos.y, tgt.x - me.pos.x),
                        math.atan2(tgt.z - me.pos.z, max((tgt - me.pos).flat(), 1e-6)), reach=d)
        ok = hit is None or dist(hit, tgt) < 1.0
        s.air_line = (now, p, me.pos, ok)
        return ok

    def air_open_sky(s, now, tid):
        """(custom, Nov 20) For a Reach bomber: whether the man tid has open air over him, AIR_SKY_RAYS[0] or more of 4
        rays from his eye clear REACH_BOMB_OVER u at AIR_SKY_RAYS[1] deg up (Terrain.aim_hit, a round's: shot_los up a
        line that steep read blocked over men in the open); rechecked every AIR_SKY_EVERY s. True for any other pilot.
        tools/banshee_sim.py, Boneyard: the Demon pilot's 270-310 s rides at Normal's base and over the blue one, a
        kill each, spent 40-50% of their rows on "out of sight, the run goes on", on men under its decks."""
        if not s.reach_bomber() or not isinstance(tid, int):
            return True
        c = s.__dict__.setdefault("air_sky", {})
        e = c.get(tid)
        b = s.per.beliefs.get(tid)
        if b is None:
            return True
        if e is None or now - e[0] >= AIR_SKY_EVERY or (e[2] - b.pos).flat() > 1.0:
            T = s.air_terrain()
            if not hasattr(T, "aim_hit"):
                return True
            at = b.pos + Vec(0.0, 0.0, EYE)
            n = sum(1 for k in range(4) if T.aim_hit(at, k * math.pi / 2, math.radians(AIR_SKY_RAYS[1]),
                                                    reach=REACH_BOMB_OVER) is None)
            e = c[tid] = (now, n >= AIR_SKY_RAYS[0], b.pos)
        return e[1]

    def air_hunt(s, now, me, snap):
        """(custom, Nov 19) A pilot's man while none is in sight and its run keeps none (air_keep): the nearest living
        enemy its beliefs hold from the last AIR_HUNT_S within AIR_HUNT_R, else None. Its run flies at him to get its
        eyes on him; its guns wait for the clear line (fire_gate) as on a kept man."""
        best = None
        for k, b in s.per.beliefs.items():
            if not isinstance(k, int) or now - b.t > AIR_HUNT_S:
                continue
            p = snap.player(k)
            if p is None or not p.alive or p.team == me.team or s.air_banned(now, k):
                continue
            d = dist(me.pos, b.pos)
            if d <= AIR_HUNT_R and (best is None or d + s.air_crowd(now, me, k) < best[0]):
                best = (d + s.air_crowd(now, me, k), k)
        return best[1] if best is not None else None

    def air_crowd(s, now, me, tid):
        """(custom, Nov 19) AIR_CROWD_W u for each other enemy known in the last 2 s within AIR_CROWD_R of man tid."""
        if s.reach_bomber():
            # (custom, Nov 20) a Reach bomber's bomb kills a bunch: men by him draw it in (AIR_BUNCH_W each in its
            # blast), not off
            return -AIR_BUNCH_W * s.air_near_n(now, tid, AIR_BUNCH_R)
        return AIR_CROWD_W * s.air_near_n(now, tid, AIR_CROWD_R)

    def air_near_n(s, now, tid, r):
        """(custom, Nov 20) How many other enemies known in the last 2 s stand within r of man tid."""
        b = s.per.beliefs.get(tid)
        if b is None:
            return 0
        return sum(1 for k, o in s.per.beliefs.items() if k != tid and isinstance(k, int) and now - o.t < 2.0
                   and dist(o.pos, b.pos) < r)

    def air_pick(s, now, me, seen):
        """(custom, Nov 19) A pilot's man for a new run among those in sight: the nearest by distance + air_crowd (a
        Reach bomber: the nearest less the bunch round him)."""
        return min(seen, key=lambda k: dist(me.pos, s.per.beliefs[k].pos) + s.air_crowd(now, me, k))

    def air_hot(s, now, me, v, snap):
        """(custom, Nov 19) A Banshee that lost AIR_HOT_LOSS of its body ("left") in the last AIR_HOT_S with AIR_HOT_MEN
        or more enemies in sight: the heading away from them (their middle), else None."""
        left = v.get("left") if v is not None else None
        if not isinstance(left, (int, float)) or isinstance(left, bool):
            return None
        hist = s.__dict__.setdefault("air_left", [])
        hist.append((now, float(left)))
        while hist and now - hist[0][0] > AIR_HOT_S:
            hist.pop(0)
        seen = [s.per.beliefs[k].pos for k in s.per.visible_enemies() if k in s.per.beliefs]
        if len(seen) < AIR_HOT_MEN or hist[0][1] - left < AIR_HOT_LOSS:
            return None
        cx, cy = sum(p.x for p in seen) / len(seen), sum(p.y for p in seen) / len(seen)
        return s.air_away(me, Vec(cx, cy, me.pos.z))

    def air_hold_off(s, now, me, tid, snap, act):
        """(custom, Nov 19) A Reach pilot's man in a bunch (AIR_CROWD_MAX or more of his within AIR_CROWD_R) with none of
        ours on foot within AIR_BUNCH_MATE of him: no run. It flies to its teammates on foot (their middle), at the map's
        travel height, round them once there, guns off, till the bunch is in a fight with ours or a man strays.
        tools/banshee_sim.py, Boneyard: the Demon pilot's first ride went straight at Normal's whole team at its spawn
        and died at 27-46 s in four of six games, the Banshee then gone 180 s. True when it took over."""
        b = s.per.beliefs.get(tid)
        if b is None or s.air_near_n(now, tid, AIR_CROWD_R) < AIR_CROWD_MAX:
            return False
        mates = [p.pos for p in snap.players if p.team == me.team and p.alive and p.id != me.id
                 and p.vehicle in (None, -1)]
        if not mates or any(dist(q, b.pos) < AIR_BUNCH_MATE for q in mates):
            return False
        if not s.air_over_mates(me, snap, act, tid):
            return False
        s.note("air: their bunch on its own, holding off with ours")
        return True

    def reach_bomber(s):
        """(custom, Nov 20) A Reach Banshee's pilot: its kills are its bomb's, its body 38 DMR rounds (the owner)."""
        return s.game == "reach" and getattr(s, "veh_kind", "banshee") == "banshee" and getattr(s, "seat", "") == "driver"

    def boost_open(s, me, v, yaw):
        """(custom, Nov 20) A Reach bomber's boost only with AIR_BOOST_OPEN u open along yaw at its height (fly_probe,
        the wing tips too). tools/banshee_sim.py, Boneyard: boosted at 13 u/s across Normal's spawn it overshot into a
        slot in their base's west side, walls 0.6-4 u off on 15 of 16 headings, and never got out (400 s)."""
        Ta = s.air_terrain()
        if not hasattr(Ta, "fly_clear"):
            return True
        floor = me.pos.z - Ta.height_over(me.pos.x, me.pos.y, me.pos.z)
        avoid = (Ta.oob_avoid() if hasattr(Ta, "oob_avoid") else []) + \
            [("box",) + tuple(bx) for bx in vehicles.air_nofly(s.base_map())]
        return s.fly_probe(Ta, me.pos, yaw, AIR_BOOST_OPEN, floor, avoid, (-0.6, 0.0, 0.8)) >= AIR_BOOST_OPEN

    def air_seek(s, now, me, snap, act):
        """(custom, Nov 20) A Reach bomber with nobody to go after: to their base (the map's flag of their team), where
        their dead come back in, along the learned high air (fly_way) at the map's travel height, full throttle; round it
        once there, guns off, its eyes out for them. The owner: "I don't want the Banshee to survive long if they have
        zero presence on the map". tools/banshee_sim.py, Boneyard: the 17-, 15- and 14-kill games' kills and a 7-kill
        ride came by Normal's spawn, men walking out in the open; over its own team (air_over_mates) the Demon pilots
        sat boxed in by the scaffolding at 0.1-0.4 u/s for 100-220 s of a ride, and to where men were last known it
        flew 200-300 s rides over the blue base at men under its decks, a kill a ride. False with no base known.
        Its spot: the open air (air_loiter_spots) nearest their base: the base flag itself, inside Normal's base
        structures, held pilots wedged in its walls at 0.1 u/s for whole rides, and off the learned air at the map's
        east edge another crawled 491 s. To the middle of the men it knew of instead, its goal swung between the two
        bases into the scaffolding (90 s, no kill, after a 10-kill start over their spawn)."""
        mid = s.air_fight_mid(now, me, snap) or (s.map.get("flags") or {}).get((s.team + 1) % 2)
        if mid is None:
            return False
        Ta = s.air_terrain()
        # (the most open spots, AIR_SEEK_OPEN u on 8 headings, while they are being found the loiter spots: one 6 u
        # open by Normal's flag had walls just west and held pilots circling into them)
        spots = s.air_open_spots(Ta) or s.air_loiter_spots(Ta)
        goal = min(spots, key=lambda q: (q - mid).flat()) if spots else mid
        # (custom, Nov 20) the spot kept while it is within AIR_SEEK_KEEP u as near their men as the nearest (their
        # middle moves every tick; a new spot each tick swung the pilot between them)
        old = getattr(s, "_air_seek_goal", None)
        if old is not None and spots and old in spots and (old - mid).flat() <= (goal - mid).flat() + AIR_SEEK_KEEP:
            goal = old
        s._air_seek_goal = goal
        own = vehicles.CLEARANCE_MAP.get(s.base_map(), {}).get(getattr(s, "veh_kind", None) or "banshee")
        up = own["travel"] if own is not None else s.air_heights(Ta)[1]
        flat = (goal - me.pos).flat()
        way = Ta.fly_way(me.pos, goal, "high", ahead=AIR_SEEK_AHEAD) if flat > AIR_HOLD_R else None
        # (a spot is at the travel height already; the learned air's cells and a bare place are floors)
        aim, aim_z = (way, way.z + up) if way is not None else (goal, goal.z + (0.0 if spots else up))
        det = s.nofly_detour(me.pos, aim)            # (round a no-fly box, not through it)
        if det is not None:
            aim = det
        to = math.atan2(aim.y - me.pos.y, aim.x - me.pos.x)
        act.pitch = max(-0.3, min(0.4, math.atan2(aim_z - me.pos.z, max((aim - me.pos).flat(), 4.0)) * 1.5))
        if flat > AIR_SEEK_SIT:
            act.yaw, act.forward = to, min(1.0, 0.3 + flat / AIR_HOLD_R)
        else:
            # there: held over it, the nose on their base for their next men out (round it, it flew into walls)
            act.yaw, act.forward = math.atan2(mid.y - me.pos.y, mid.x - me.pos.x), 0.0
            act.pitch = max(-0.3, min(0.3, (goal.z - me.pos.z) * 0.3))
        act.strafe, act.fire = 0.0, False
        s.air_run = None
        s.att = ["seek", None, round(goal.x, 1), round(goal.y, 1)]
        s.note("air: nobody in sight, to where they were")
        return True

    def air_fight_mid(s, now, me, snap):
        """(custom, Nov 20) Where a Reach bomber's men are: the middle (median x and y, the floor height of the nearest)
        of the living enemies on foot its beliefs hold from the last AIR_SEEK_KNOWN s, else None. tools/banshee_sim.py,
        Boneyard: held by Normal's base it waited there 290 s of a 445 s ride, one kill, while Normal fought 35-50 u
        off round the scaffolding and its runs at them from there ran out of time (AIR_CHASE_S) on the way."""
        ps = []
        for k, b in s.per.beliefs.items():
            if not isinstance(k, int) or now - b.t > AIR_SEEK_KNOWN:
                continue
            p = snap.player(k)
            if p is not None and p.alive and p.team != me.team and p.vehicle in (None, -1):
                ps.append(b.pos)
        if not ps:
            return None
        xs, ys = sorted(q.x for q in ps), sorted(q.y for q in ps)
        m = Vec(xs[len(xs) // 2], ys[len(ys) // 2], 0.0)
        return Vec(m.x, m.y, min(ps, key=lambda q: (q - m).flat()).z)

    def air_open_spots(s, T):
        """(custom, Nov 20) Of the loiter spots (air_loiter_spots, once all found), those AIR_SEEK_OPEN u open on 8
        headings (out of bounds and the no-fly boxes counted) and AIR_SEEK_NOFLY u or more off a no-fly box; found
        AIR_SEEK_STEP spots a call, kept on the terrain. Empty until then."""
        st = T.__dict__.get("_air_open")
        lo = T.__dict__.get("_air_loiter")
        if st is None:
            if lo is None or lo["todo"]:
                s.air_loiter_spots(T)
                return []
            st = T._air_open = {"todo": list(lo["spots"]), "spots": []}
        if st["todo"]:
            avoid = (T.oob_avoid() if hasattr(T, "oob_avoid") else []) + \
                [("box",) + tuple(bx) for bx in vehicles.air_nofly(s.base_map())]
            batch, st["todo"] = st["todo"][:AIR_SEEK_STEP], st["todo"][AIR_SEEK_STEP:]
            for p in batch:
                if not s.in_nofly(p, pad=AIR_SEEK_NOFLY) and all(
                        T.fly_clear(p, k * math.pi / 4, AIR_SEEK_OPEN, avoid=avoid) >= AIR_SEEK_OPEN for k in range(8)):
                    st["spots"].append(p)
            if st["todo"]:
                return []
        return st["spots"]

    AIR_LOITER_OPEN, AIR_LOITER_EVERY, AIR_LOITER_STEP = 6.0, 3, 8   # (custom, Nov 19) air_loiter_spots

    def air_loiter_spots(s, T):
        """(custom, Nov 19) Open air a pilot may wait in on this map: the learned "high" fly cells (people's and bots'
        flying, maps rides.json), every AIR_LOITER_EVERY-th, at the map's travel height over their floor, with no kill
        volume at or AIR_HEADROOM over it and AIR_LOITER_OPEN u open on 8 headings. Kept on the terrain, built
        AIR_LOITER_STEP cells a call (all at once took 3.5 s on Boneyard: a live tick stalled); the spots so far until
        then. Empty where the map has none learned."""
        st = T.__dict__.get("_air_loiter")
        if st is None:
            cells = (getattr(T, "fly_cells", {}) or {}).get("high") or {}
            st = T._air_loiter = {"todo": sorted(cells.items())[::s.AIR_LOITER_EVERY], "spots": []}
        if st["todo"]:
            from .terrain import AIR_HEADROOM
            own = vehicles.CLEARANCE_MAP.get(s.base_map(), {}).get(getattr(s, "veh_kind", None) or "banshee")
            up = own["travel"] if own is not None else s.air_heights(T)[1]
            avoid = T.oob_avoid() if hasattr(T, "oob_avoid") else []
            batch, st["todo"] = st["todo"][:s.AIR_LOITER_STEP], st["todo"][s.AIR_LOITER_STEP:]
            for (cx, cy), fz in batch:
                p = Vec(cx / 2.0, cy / 2.0, fz + up)
                if s.in_nofly(p, pad=2.0):
                    continue
                if hasattr(T, "kill_hit") and T.has_kill_volumes() and (
                        T.kill_hit([p.x], [p.y], p.z)[0] or T.kill_hit([p.x], [p.y], p.z + AIR_HEADROOM, safes=False)[0]):
                    continue
                if all(T.fly_clear(p, k * math.pi / 4, s.AIR_LOITER_OPEN, avoid=avoid) >= s.AIR_LOITER_OPEN
                       for k in range(8)):
                    st["spots"].append(p)
        return st["spots"]

    def air_over_mates(s, me, snap, act, tid=None):
        """(custom, Nov 19) A Reach pilot to its teammates on foot (their middle) at the map's travel height, round them
        once there, guns off (air_hold_off; and with nobody to go after, Bot.drive). False with none."""
        mates = [p.pos for p in snap.players if p.team == me.team and p.alive and p.id != me.id
                 and p.vehicle in (None, -1)]
        if not mates:
            return False
        c = Vec(sum(q.x for q in mates) / len(mates), sum(q.y for q in mates) / len(mates),
                sum(q.z for q in mates) / len(mates))
        Ta = s.air_terrain()
        h = Ta.height_over(me.pos.x, me.pos.y, me.pos.z)
        own = vehicles.CLEARANCE_MAP.get(s.base_map(), {}).get(getattr(s, "veh_kind", None) or "banshee")
        want = own["travel"] if own is not None else s.air_heights(Ta)[1]
        # (custom, Nov 19) the open air nearest them (air_loiter_spots), not their middle: on Boneyard that fell in the
        # scaffolding west of the middle, and the pilot held over it boxed in, 72% of a 644 s ride at 0.1 u/s
        spots = s.air_loiter_spots(Ta)
        spot = min(spots, key=lambda q: (q - c).flat()) if spots else None
        goal = spot if spot is not None else c
        flat = (goal - me.pos).flat()
        way = Ta.fly_way(me.pos, goal, "high") if spot is not None and flat > 3 * AIR_HOLD_R else None
        aim = way if way is not None else goal
        to = math.atan2(aim.y - me.pos.y, aim.x - me.pos.x)
        act.yaw = to if flat > AIR_HOLD_R else to + math.pi / 2       # (round them once there)
        act.pitch = (max(-0.3, min(0.4, math.atan2(goal.z - me.pos.z, max(flat, 4.0)) * 1.5)) if spot is not None
                     else max(-0.3, min(0.4, (want - h) * 0.1)))
        # (custom, Nov 20: full throttle round them too, 0.7 held it ~5 u/s, the speed the men's guns hit hardest)
        act.forward, act.strafe, act.fire = 1.0, 0.0, False
        s.air_run = None
        s.att = ["hold", tid, round(c.x, 1), round(c.y, 1)]
        return True

    def air_away(s, me, frm):
        """(custom, Nov 19) A pilot's way off from frm: away from it plus toward its living teammates (their middle, when
        5 u off or more). Straight away from Normal's bunch at its spawn took a Banshee over their base and into the
        map's edge kill zones, 6-8 of them with a line to it (tools/banshee_sim.py)."""
        ax, ay = me.pos.x - frm.x, me.pos.y - frm.y
        n = math.hypot(ax, ay) or 1.0
        ax, ay = ax / n, ay / n
        snap = getattr(s, "air_snap", None)
        mates = [p.pos for p in (snap.players if snap is not None else ()) if p.team == me.team and p.alive and p.id != me.id
                 and p.vehicle in (None, -1)]
        if mates:
            fx = sum(p.x for p in mates) / len(mates) - me.pos.x
            fy = sum(p.y for p in mates) / len(mates) - me.pos.y
            m = math.hypot(fx, fy)
            if m > 5.0:
                ax, ay = ax + fx / m, ay + fy / m
        return math.atan2(ay, ax)

    def run_hold(s, now, me, snap):
        """(custom, Nov 17) The man of a pilot's attack run while he is out of its sight and another man is in it: kept
        (air_keep) and last seen within AIR_RUN_HOLD_S; else None (a new man is picked)."""
        tid = s.air_keep(now, me, snap)
        # (custom, Nov 20) a Reach bomber's only for a man in sight already in its bomb's reach (AIR_BOMBER_SWITCH_R)
        sw = AIR_BOMBER_SWITCH_R if s.reach_bomber() else AIR_RUN_SWITCH_R
        if tid is not None and any(k in s.per.beliefs and dist(me.pos, s.per.beliefs[k].pos) < sw
                                   for k in s.per.visible_enemies()):
            return None                      # (custom, Nov 19: a man in sight near enough: him, AIR_RUN_SWITCH_R)
        return tid if tid is not None and now - s.per.last_seen.get(tid, -99.0) < AIR_RUN_HOLD_S else None

    def run_target(s, seen):
        """(custom, Nov 13) The man of a pilot's attack run when he is among those in sight, else None."""
        run = getattr(s, "air_run", None)
        return run[1] if run is not None and run[1] in seen else None

    def air_pass(s, now, me, tid, b, aim_at, act, v=None):
        """A Banshee's attack runs (PASS_* above, the player's flying): "in", the nose on him (it flies where it looks:
        act.yaw / act.pitch come aimed from drive), the cannons on target inside CANNON_R, Reach's boost past CANNON_R
        and its pull-back turn (AIR_TIGHT_TURN; v: the vehicle, for its heading); within PASS_OVER
        flat of him, or with him behind, "out": on along the run's heading, climbing to the travel height, until
        PASS_EXTEND flat off or PASS_OUT_S, then the turn back (half throttle its first second) into the next run.
        Never hovering in place (the old side-to-side gun run read as glitching)."""
        Ta = s.air_terrain()
        h = Ta.height_over(me.pos.x, me.pos.y, me.pos.z)
        travel = s.air_heights(Ta)[1]
        flat = (b.pos - me.pos).flat()
        run = getattr(s, "air_run", None)
        behind = abs(wrap(math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x) - me.yaw)) > math.pi / 2
        if run is None or run[1] != tid:
            # (custom, Nov 8) a man ahead AIR_RUN_FROM or more off is dived on now, a new run or a new man in the middle
            # of one: only one behind or under it starts on the way out. Every new target 8-15 u off began with the way
            # out, PASS_OUT_S with the guns off: live Blood Crash 20261108-151434, 9 of a Demon pilot's 16 runs ended on
            # a target switch, median run 0.13 s ("The banshee doesnt do its strafe run long enough", the owner)
            dive = flat >= PASS_START or (not behind and flat >= AIR_RUN_FROM)
            # (custom, Nov 25) the bombable man (air_bomb_man) ahead: dived on at once; behind: the way out already
            # under way goes on, not restarted
            bomb_man = isinstance(tid, int) and getattr(s, "air_bomb_on", None) == tid
            if bomb_man and not dive and not behind:
                dive = True
                s.note("air: the bombable man ahead, dived on at once")
            if bomb_man and not dive and run is not None and run[0] == "out":
                run = s.air_run = ["out", tid, run[2], run[3]]
            else:
                run = s.air_run = ["in" if dive else "out", tid,
                                   run[2] if dive and run is not None and run[0] == "in" else now, me.yaw]
        # (custom, Nov 8: the low end AIR_RUN_LOW, was 5 u: the owner's Halo 4 dives fired from 2.6 u up, 7 of his 63
        # shooting rows under 5 u within 12 u of the man; air_guard's look along the dive still pulls out of the ground)
        # (custom, Nov 25) a Reach bomber with its bomb selected and not yet let go (rod "to", 0.25 s to its shot) stays
        # on its run, the nose on him, while it has AIR_BOMB_HOLD_H u under it. Live Spire 20261125-183823, one pilot on
        # one man at 406.0, 414.6 and 476.3 s: the bomb selected 14-18 u out, the run over ("pass", the nose up) 0.3 s
        # later 4-6 u flat from him, "off him before the shot, the bomb kept"; its two bombs that went were selected
        # 10-11 u flat out
        rod = getattr(s, "rod", None)
        bomb_up = s.reach_bomber() and rod is not None and rod[0] == "to" and h >= AIR_BOMB_HOLD_H
        over_run = flat < PASS_OVER or (behind and flat < PASS_START) or (h < AIR_RUN_LOW and flat < 12.0)
        if (s.reach_bomber() and isinstance(tid, int) and now >= getattr(s, "rod_next", 0.0)
                and me.pos.z - b.pos.z > AIR_BOMB_STEEP_UP and (not behind or flat < PASS_OVER)):
            # (custom, Nov 25) a Reach bomber high over its man with its bomb ready dives on down at him: the run is
            # over only inside PASS_OVER of him (all three axes) or AIR_BOMB_HOLD_H over the floor, not PASS_OVER flat
            # of him from any height. Live Spire 20261125-193322: its runs came in 12-24 u over their man and ended
            # ("pass") 6 u flat from him, 19-24 u off by height, past the bomb's 18 u: 427.1 s (6 u flat, 19 u up, a
            # line all the run, the view on him 73% of it, no bomb), 354.9, 704.6; 15 of 62 dives had a shot
            over_run = dist(me.pos, b.pos) < PASS_OVER or h < AIR_BOMB_HOLD_H
        if run[0] == "in" and not bomb_up and over_run:
            run[:] = ["out", tid, now, me.yaw]                 # past him: on, straight, climbing
        elif (run[0] == "out" and not over_run and not behind and isinstance(tid, int)
              and getattr(s, "air_bomb_on", None) == tid and now >= getattr(s, "air_hot_until", 0.0)):
            # (custom, Nov 25) on the way out with the bombable man ahead of it and not past him: back in on him
            run[:] = ["in", tid, now, me.yaw]
            s.note("air: the bombable man ahead, back in")
        # (the next run starts from the player's run height: 10-35 u up; flown in a harness the old 0.3 climb to 22 u
        # off left it 3-8 u over the floor, his median was 26)
        start_h = max(PASS_START_MIN, min(travel, PASS_START_H))   # (a map with no flying learned: travel 9 u)
        own = vehicles.CLEARANCE_MAP.get(s.base_map(), {}).get(getattr(s, "veh_kind", None) or "banshee")
        if own is not None:
            # (custom, Nov 19) where the player's own flying on this map is known (vehicles.CLEARANCE_MAP), his height
            # there: Boneyard's 7 u (the bomb from 6.5 u over him, REACH_BOMB_OVER), not 12 u up inside the soft kill
            # boxes over its structures (tools/banshee_sim.py: 44% of a long ride's ticks levelled under them)
            start_h = own["travel"]
        # (custom) never over the room the map's roof leaves (air_ceiling): Halo 4 Blood Crash's soft kill from 12.2 z
        # holds a pilot under 9.7 z over floors at 0, and a run start 11 u up was never reached, so every way out ran
        # its whole PASS_OUT_S with the guns off and the pull up fought the roof guard (live 20261108-024522: 567 of
        # 1778 Demon pilot rows on the way out, 92 shots in all)
        room = s.air_ceiling(me.pos.x, me.pos.y, Ta) - (me.pos.z - h)
        if math.isfinite(room):
            start_h = max(AIR_ROOM_MIN, min(start_h, room - AIR_ROOM_SPARE))
        # (custom, Nov 19) or as high as it may go here: its climb held level by a kill volume over it or the roof's band
        # (kill_climb_guard / air_roof_guard, climb_capped). Boneyard's start height (~0.5 z) is inside the soft kill
        # boxes over its structures: never reached, every way out ran its whole PASS_OUT_S with the guns off
        capped = now - getattr(s, "climb_capped", -9.0) < 0.5
        # (custom, Nov 19) the player's own way out on this map where known (vehicles.CLEARANCE_MAP extend / out_s)
        extend, out_s = (own.get("extend", PASS_EXTEND), own.get("out_s", PASS_OUT_S)) if own else (PASS_EXTEND, PASS_OUT_S)
        if s.bomb_kept():
            # (custom, Nov 29, the owner: "The maps that are more congested theyre pretty bad on") a kept bomb's way out
            # is the owner's own on every map (his Boneyard passes: a median 12.7 u flat, 3.1 s pass to pass), not 22 u
            # and 6 s; the bomb's 3.2 s recharge is over by the turn back. Live Forge World 20261129-004457: 11.4 of the
            # 12.9 s its pilots spent opening past the bomb's 18 u were on the way out ("pass"); Breakneck
            # 20261129-144004's opened at 3.8 u/s. Boneyard, the best bombing map, already flew 13 u / 3.5 s
            extend, out_s = min(extend, AIR_BOMBER_EXTEND), min(out_s, AIR_BOMBER_OUT_S)
        far = flat >= extend and (h >= start_h - 1.0 or capped)
        # (custom, Nov 19) Reach: shot up by several at once, out away from them AIR_HOT_OUT s (air_hot)
        # (custom, Nov 20: not a Reach bomber, its kills first, the owner: shot at by Normal's team walking out of its
        # spawn it broke off 23 u short of the bomb's reach, the bomb ready, and died at 10 s without one)
        hot = s.air_hot(now, me, v, None) if (s.game == "reach" and not s.reach_bomber()
                                              and now >= getattr(s, "air_hot_until", 0.0)) else None
        if hot is not None:
            s.air_hot_until, s.air_hot_yaw = now + AIR_HOT_OUT, hot
        # (custom, Nov 19) a man among AIR_CROWD_MAX or more of his: a bomb run only. With the bomb not ready (just
        # dropped, recharging) off away from them, out of their guns' sight, until it is
        if (s.game == "reach" and isinstance(tid, int) and getattr(s, "rod", None) is None
                and now < getattr(s, "rod_next", 0.0) and now >= getattr(s, "air_hot_until", 0.0)
                and s.air_near_n(now, tid, AIR_CROWD_R) >= AIR_CROWD_MAX and dist(me.pos, b.pos) < AIR_CROWD_OFF):
            s.air_hot_until = now + min(AIR_HOT_OUT, getattr(s, "rod_next", now) - now + 0.3)
            s.air_hot_yaw = s.air_away(me, b.pos)
            s.note("air: bombed the bunch, off till the next")
        if now < getattr(s, "air_hot_until", 0.0):
            if run[0] != "out" or run[3] != s.air_hot_yaw:
                run[:] = ["out", tid, now, s.air_hot_yaw]
            s.note("air: shot up by several, breaking off")
        if run[0] == "out" and (far or now - run[2] > out_s) and now >= getattr(s, "air_hot_until", 0.0):
            run[:] = ["in", tid, now, me.yaw]                  # far and high enough: the turn back into the next run
        act.strafe = 0.0
        # shot at (its shield or body down since the last tick): a jink, a side swerve held AIR_JINK_S, outside its own
        # firing (and Reach's boost with it, its decoded right button); a straight line is what gets a Banshee killed
        vit = me.shield + me.health
        if vit < getattr(s, "air_vit", vit) - 0.02 and now >= getattr(s, "air_jink", (0.0,))[0]:
            s.air_jink = (now + AIR_JINK_S, s.rng.choice((-1.0, 1.0)))
        s.air_vit = vit
        jink = getattr(s, "air_jink", (0.0, 0.0))
        jinking = now < jink[0] and (run[0] == "out" or dist(me.pos, b.pos) > CANNON_R)
        if run[0] == "out":
            act.yaw, act.pitch, act.forward = run[3], (0.6 if h < start_h else 0.0), 1.0
            act.fire = False
            act.fire2 = now < getattr(s, "fire2_until", 0.0)   # (a press already going is held through)
            # (custom, Nov 15) Reach: boosted out, as the player, once a bomb under way is done (Nov 20: a bomber only
            # with its way open, boost_open)
            act.fire2 = act.fire2 or (s.game == "reach" and getattr(s, "rod", None) is None
                                      and (not s.reach_bomber() or s.boost_open(me, v, run[3])))
            if jinking:
                act.yaw += AIR_JINK * jink[1]
                act.fire2 = act.fire2 or s.game == "reach"
                s.note("air: shot at, jinking")
            s.boost(act)
            s.att = ["pass", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
            return
        if bomb_up:
            s.bomb_aim = (now, act.yaw, act.pitch)   # (custom, Nov 25: kept through the guards, Bot.think)
        elif s.kept_bomb_aim(now, me, tid, b, h):
            s.bomb_aim = (now, act.yaw, act.pitch, "kept")   # (custom, Nov 29: the kept bomb's, Bot.kept_bomb_aim)
        # (custom, Nov 20) Reach's Banshee, whose bomb is its kill (every Banshee kill in tools/banshee_sim.py): in at
        # full throttle, no half-throttle first second and no AIR_RUN_SPEED governor (the owner's Halo 4 cannon dives).
        # The sim's Normal men hit a Banshee at 0-6 u/s about twice as hard per man as at 9+ u/s, and with the owner's
        # count of its body (38 DMR rounds) the Demon pilot's median 4.4 u/s on its runs died in 16-48 s
        reach_bomber = s.game == "reach" and getattr(s, "veh_kind", "banshee") == "banshee"
        act.forward = 0.5 if now - run[2] < 1.0 and not reach_bomber else 1.0
        if dist(me.pos, b.pos) <= CANNON_R and not reach_bomber:
            # (custom, Nov 8) in gun range the dive slows to the owner's AIR_RUN_SPEED (his Halo 4 Blood Crash dives,
            # 20261108-144947, his F9s "This is how you should use the banshee": 63 rows with his crosshair on a man,
            # 10-19 u off, 4.6-9.6 u up, nose 23-46 deg down, 4.6-10 u/s, median 5.8). At full throttle, about 12 u/s,
            # air_guard's look 1.2 s down the nose reached the ground on 44 of those 63 rows and ended the run before a
            # shot; at 6 u/s on 8. A governor, not a set throttle: Reach's Banshee flies 4.3 u/s unboosted and keeps its
            # throttle
            spd = me.vel.length()
            act.forward = max(AIR_RUN_THROTTLE_MIN, min(act.forward, 1.0 - (spd - AIR_RUN_SPEED) * 0.25))
        # (the ground on the way in: air_guard's look along the dive pulls out of it and ends the run; the flat 4 u floor
        # that held the nose up here kept every dive off him). Out of gun range it holds the run's height and dives
        # once in range: nosed straight at him from 60 u it glided down into the rising ground between and the pull-out
        # ended the run before a shot (tools/air_replay.py, Shrine)
        if dist(me.pos, b.pos) > CANNON_R and h < start_h:
            act.pitch = max(act.pitch, min(0.4, (start_h - h) * 0.08))
        # (custom, Nov 17) Reach, the bomb ready: in over him, REACH_BOMB_OVER up, then the nose (on him, from drive)
        # dives onto him as the owner's bomb kills did; under that height and short of the bomb's reach it climbs
        # toward that height over him. Once there in this run (bomb_dive: the run's start) it dives, no climbing back
        bomb_lo, bomb_hi = REACH_BOMB_R if s.game == "reach" else FUELROD_R
        if reach_bomber:
            # (custom, Nov 20) tools/banshee_sim.py, 8 Demon games: bombs let go 15-18 u flat off killed 1 in 14, 12-15 u
            # 36%, 6-9 u 2 of 3
            bomb_hi = min(bomb_hi, AIR_BOMBER_DROP_R)
        over = me.pos.z - b.pos.z
        if over >= REACH_BOMB_OVER:
            s.bomb_dive = run[2]
        if (s.game == "reach" and getattr(s, "veh_kind", "banshee") == "banshee" and getattr(s, "rod", None) is None
                and now >= getattr(s, "rod_next", 0.0) and getattr(s, "bomb_dive", None) != run[2]
                and over < REACH_BOMB_OVER and flat > bomb_lo and dist(me.pos, b.pos) <= CANNON_R
                # (custom, Nov 20) a Reach bomber climbs only short of the bomb's reach; inside it the nose stays on him.
                # Climbing inside it, the nose never came onto him: tools/banshee_sim.py, bomb ready, flown over its man
                # 1-4 u flat and 5-7 u up, no bomb, run after run
                # (custom, Nov 29) a kept bomb's reach is the snap's 18 u (air_snap_bomb), not AIR_BOMBER_DROP_R: live
                # Breakneck 20261129-144004, bot 7 climbed at 11-18 u with its yaw on him, the view 35 deg over his
                # feet, on all 123 of its "climbing over him" rows the snap could have bombed from
                and not (reach_bomber and dist(me.pos, b.pos) <= (REACH_BOMB_R[1] if s.bomb_kept() else bomb_hi))):
            up = math.atan2(b.pos.z + REACH_BOMB_OVER - me.pos.z, max(flat, 1.0))
            act.pitch = max(act.pitch, min(0.35, up + 0.05))
            s.note("air: bomb ready, climbing over him")
        if reach_bomber and flat > AIR_OVER_R and not s.air_line_clear(now, me, b.pos):
            # (custom, Nov 20) its line to him blocked (the level between), his sky open (air_open_sky): over the top to
            # him at its start height, then down on him from over him as the owner's bomb kills came (REACH_BOMB_OVER).
            # tools/banshee_sim.py, Boneyard: of the Normal men within 40 u of the Banshee 1 in 5 had a round's line
            # from it, the rest behind the structures, while most stood under open sky; nosed at them through the
            # structures it turned off walls ("wall ahead") on 20-25% of its rows
            act.pitch = max(-0.2, min(0.4, (start_h - h) * 0.12))
            act.fire = False
            way = s.nofly_detour(me.pos, b.pos)      # (round a no-fly box, not through it)
            if way is not None:
                act.yaw = math.atan2(way.y - me.pos.y, way.x - me.pos.x)
                s.note("air: round the no-fly box to him")
            s.note("air: over the top to him")
        if jinking:
            act.yaw += AIR_JINK * jink[1]
            act.fire2 = act.fire2 or s.game == "reach"
            s.note("air: shot at, jinking")
        # the nose on him within AIR_GUN_R (the cannons' bolts and their aim assist), not only the hand gun's man-sized
        # window: live (Shrine 20261104-154714, bot 9's Banshee) 428 run ticks under 28 u fired 43
        ya, pa = angles_to(eye(me), aim_at)
        d = dist(me.pos, b.pos)
        r = math.atan2(AIR_GUN_R, max(d, 1.0))
        on = s.aim.on_target(me, aim_at) or (abs(wrap(ya - act.yaw)) < r and abs(pa - act.pitch) < r)
        act.fire = on and d < CANNON_R
        # the second input is Reach's boost here (Bot.boost), nothing else: a Banshee's bomb is never on it.
        # The bomb is cycled to like a secondary weapon and fired with the main trigger (Halo 4: key 1 is +0x40 0x400,
        # then a tap of the trigger, then 1 again, the same as Reach's fuel rod): can_cycle, Halo 4 and Reach only.
        # Live Nov 7 with a bot pilot, Halo 3's and H2A's cycle and second input fired nothing but the cannons: their
        # bomb input is not decoded. Halo 4's second input is the Mantis's rockets
        if s.game == "reach":
            # (custom, Nov 15) boosted in from past gun range with the nose on the way to him, then the dive at
            # AIR_RUN_SPEED; turning back hard with him off the nose: the throttle pulled back, no boost (its tighter
            # turn: AIR_TIGHT_TURN)
            ya_way = math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x)
            off_nose = abs(wrap(ya_way - s.heading(me, v))) if v is not None else 0.0
            # (custom, Nov 20) a Reach bomber turns back hard only on a man near it; one far off is turned onto at speed
            # (pulled back 40-55 u out it sat at 4-5 u/s for seconds under their guns)
            if off_nose > AIR_TIGHT_TURN and (not reach_bomber or flat < AIR_BOMBER_TIGHT_R):
                # (custom, Nov 20) a Banshee rolls round at AIR_BOMBER_TURN throttle (~93 deg/s in the owner's turn
                # rates), not stopped on full reverse: a pilot turning back sat at 3-4 u/s under the men's guns
                act.forward, act.fire2 = (AIR_BOMBER_TURN if reach_bomber else AIR_TIGHT_THROTTLE), False
                act.fire = False
                s.note("air: pulled back, turning tight")
            # (custom, Nov 25, the owner: "Are they boosting too long in the dive and then they cant bomb?") a Reach
            # bomber boosts in only past AIR_BOMB_NO_BOOST_R of its man: it was let off one tick (0.03 s) before the
            # bomb's press. Live Spire 20261125-193322, 15 bombs: 3 kills, all with 0.8 s or less of boost in the 2 s
            # before the press (7-9 u/s); 0 kills of the 9 with 1.0-1.9 s of it (11-17 u/s). Whether the game lets a
            # bomb go that soon after a boost is not read back
            elif ((d > CANNON_R or (reach_bomber and s.boost_open(me, v, act.yaw)))
                  and (not reach_bomber or d > AIR_BOMB_NO_BOOST_R) and off_nose < TRAVEL_BOOST_CONE
                  and getattr(s, "rod", None) is None):
                act.fire2 = True                     # (not while the bomb is up: its shot goes first)
        rb = math.atan2(BOMB_GUN_R, max(d, 1.0))     # (custom, Nov 13: the bomb's wider window, its blast)
        bomb_on = on or (abs(wrap(ya - act.yaw)) < rb and abs(pa - act.pitch) < rb)
        fwd = v.get("fwd") if v is not None else None
        if reach_bomber and fwd is not None and len(fwd) == 3:
            # (custom, Nov 20) the bomb leaves along the craft's own nose, which lags the view: let go only with that nose
            # on him (the view on him with the nose still swinging sent it wide)
            ny, np_ = math.atan2(fwd[1], fwd[0]), math.atan2(fwd[2], math.hypot(fwd[0], fwd[1]))
            bomb_on = abs(wrap(ya - ny)) < rb and abs(pa - np_) < rb
        if (getattr(s, "can_cycle", s.game == "reach") and getattr(s, "veh_kind", "banshee") == "banshee" and bomb_on
                and bomb_lo <= d <= bomb_hi and getattr(s, "rod", None) is None
                and now >= getattr(s, "rod_next", 0.0) and (s.game == "reach" or me.pos.z - b.pos.z >= 2.0)):
            # (the bomb from over him; Reach's fuel rod straight on) fuel_rod() from drive does the cycle, shot, cycle
            s.rod, s.rod_next = ["to", now], now + fuelrod_times(s.game)[0]
            if s.game == "reach":
                act.fire2 = False                    # (custom, Nov 15: no boost into the bomb's shot)
        s.boost(act)
        s.att = ["run", tid, round(b.pos.x, 1), round(b.pos.y, 1)]

    def boost(s, act):
        """Reach: the player's right button in a Banshee is its boost (his speed held 8.8 u/s, not 4.3), and that button
        sets the action's +0x3C float to 1 (decoded live, tools/decode_buttons.py fire2=rmb: also bits at +0x08, +0x48,
        +0xA0, not sent: a table entry clears its bits every tick, and +0x3C is the Falcon's climb). botcore writes
        +0x3C from the vertical input (shared.h hb_vertical), so the boost hold goes out as vertical 1. (custom, Nov 15)
        That alone never boosted (bots ~5.5 u/s); act.fire2 itself now sends the controller's boost bits and trigger
        float (maps/_inputs/reach.json "fire2", the owner's Boneyard capture)."""
        if s.game == "reach" and act.fire2:
            act.vertical = 1.0

    def hog_gun_lock(s, v, me):
        """(custom, Nov 18, owner: "I would like Mythic and Demon chain gunners to have aimbot with the warthog gunner
        seat", then "DO the same for the gauss hog. for those same difficulties") A Demon's or Mythic's seat on a
        Warthog's chaingun or Gauss cannon (the gun as a hand gun, vehicles.gunner_gun HOG_LOCK_GUNS: the Rocket
        Warthog's not, which reads "warthog" too with its gun riding on it; every game): its aim locks dead on the man
        (Aim.lock)."""
        return (v is not None and vehicles.kind_of(v["kind"]) in ("warthog", "gauss")
                and vehicles.gunner_gun(v, getattr(me, "turret", "") or "") in HOG_LOCK_GUNS
                and (profiles.fixed_demon(s.p) or profiles.fixed_mythic(s.p)))

    def spin_target(s, now, me, snap):
        """(custom, Nov 18, the owner's F9 "Majorgunner in the turret shooting the ground why") The man a Warthog's
        chaingun stays spun up on once out of sight: the one the gun was last aimed at (spin_on), within SPIN_KEEP s of
        that, alive, last known within SPIN_KEEP s and SPIN_R u. Before, it was whoever's belief was newest, a radar dot
        too, picked again every tick: live reach_dlc_medium 20261118-220316, 615.9-616.2 s, the gun swung between three
        men it never saw (#4, #14, #9) 12 degrees down, trigger held, into the ground."""
        on = getattr(s, "spin_on", None)
        if on is None or now - on[1] >= SPIN_KEEP:
            return None
        p, b = snap.player(on[0]), s.per.beliefs.get(on[0])
        if p is None or not p.alive or b is None or now - b.t >= SPIN_KEEP or dist(me.pos, b.pos) >= SPIN_R:
            return None
        return on[0]

    def falcon_gun_fire(s, now, me, tid, fire):
        """(custom, Nov 25, the owner: "The falcon gunner never hits a shot" ... "Do all of them just no extra error per
        round") A Reach Falcon side gun's trigger: never on a man past vehicles.FALCON_GUN_MAX_FIRE from the gun, and in
        the campaign AI's bursts (FALCON_GUN_BURST on, then FALCON_GUN_REST off; let go that long and the next press is
        a new burst). Every tier."""
        if fire and tid is not None:
            b = s.per.beliefs.get(tid)
            o = getattr(me, "turret_origin", None) or me.pos
            if b is not None and dist(o, b.pos) > vehicles.FALCON_GUN_MAX_FIRE:
                fire = False
        st = getattr(s, "fburst", None)        # [burst began (None: none), burst ends, rest until, last round]
        if st is None:
            st = s.fburst = [None, 0.0, 0.0, -9.0]
        if now < st[2]:
            return False
        if not fire:
            if st[0] is not None and now - st[3] >= vehicles.FALCON_GUN_REST[0]:
                st[0] = None
            return False
        if st[0] is None:
            st[0], st[1] = now, now + s.rng.uniform(*vehicles.FALCON_GUN_BURST)
        if now >= st[1]:
            st[0], st[2] = None, now + s.rng.uniform(*vehicles.FALCON_GUN_REST)
            return False
        st[3] = now
        return True

    def chaingun_heat(s, dt, fire):
        """Reach's Warthog chaingun overheats: heat climbs over CHAINGUN_HEAT[0] s of fire and falls over CHAINGUN_HEAT[1]
        s off; at full the gunner lets go until it is all gone (an overheated gun cools right down)."""
        heat = getattr(s, "heat", 0.0)
        if getattr(s, "overheated", False):
            fire = False
            s.overheated = heat > 0.0
        elif fire and heat >= 1.0:
            fire, s.overheated = False, True
        s.heat = max(0.0, min(1.0, heat + (dt / CHAINGUN_HEAT[0] if fire else -dt / CHAINGUN_HEAT[1])))
        return fire

    def travel_boost(s, now, me, v, act, air):
        """The boost on the way somewhere, as the player held it (vehicles.TRAVEL_BOOST: his median hold, then his median
        gap): only along a straight leg that is open for it (the nose within TRAVEL_BOOST_CONE of where it goes, and no
        solid thing inside TRAVEL_BOOST_S s at twice its speed: the probe tools/vehicle_clearance.py measured him with),
        never at Easy (ram_boost's rule). Dropped the moment the leg closes."""
        k = vehicles.kind_of(v["kind"])
        hg = vehicles.TRAVEL_BOOST.get(k)
        # where the boost reaches the game: Reach (Bot.boost), Halo 3's ground boosters (its decoded fire2, ram_boost);
        # elsewhere the second input is a Banshee's bomb, or nothing where it is not decoded
        if hg is None or s.p.tier == "novice" or not (s.game == "reach" or (s.game == "h3" and k in vehicles.BOOSTS)):
            return
        held = s.game == "reach" and k in TRAVEL_BOOST_HELD      # (custom, Nov 15) the whole open leg
        holding = now < getattr(s, "tboost_until", 0.0)
        if not held and not holding and now < getattr(s, "tboost_next", 0.0):
            return
        T = s.air_terrain() if air else s.T()
        head = s.heading(me, v)
        if abs(wrap(act.yaw - head)) > TRAVEL_BOOST_CONE:
            s.tboost_until = 0.0
            return
        need = max(4.0, 2.0 * max(me.vel.flat(), 0.5 * vehicles.spec(k)["speed"]) * TRAVEL_BOOST_S)
        floor = me.pos.z - T.height_over(me.pos.x, me.pos.y, me.pos.z)
        clear = T.fly_clear(me.pos, head, need, floor=floor) if air else \
            T.fly_clear(Vec(me.pos.x, me.pos.y, floor), head, need, dzs=(0.8, 1.4), floor=floor)
        if clear < need:
            s.tboost_until = 0.0
            return
        if not holding:
            s.tboost_until, s.tboost_next = now + hg[0], now + hg[0] + hg[1]
            s.note("vehicle: boost on the way")
        if held:
            s.tboost_until = now + 0.25                           # (kept on while the leg stays open)
        act.fire2 = True
        s.boost(act)

    def open_way(s, me, away):
        """The heading to flee a boarder by on open ground: the vehicle's nav (Terrain.vnav) toward a point FLEE_D u
        away from him, else, of the turns off that line, the first whose ground is drivable FLEE_D u on (vroomy); else
        the line itself."""
        T = s.T()
        far = Vec(me.pos.x + FLEE_D * math.cos(away), me.pos.y + FLEE_D * math.sin(away), me.pos.z)
        with VLOCK:                                      # (custom, Nov 23: the route and its ground together, threads)
            w = T.vnav(me.pos, far) if hasattr(T, "vnav") else None
            if w is not None and (w - me.pos).flat() > 0.3:
                return math.atan2(w.y - me.pos.y, w.x - me.pos.x)
            vg = getattr(T, "vroomy", None)
            if vg is not None:
                for off in (0.6, -0.6, 1.2, -1.2, 1.9, -1.9):
                    q = Vec(me.pos.x + FLEE_D * math.cos(away + off), me.pos.y + FLEE_D * math.sin(away + off), me.pos.z)
                    try:
                        if vg[T._node(q)]:
                            return away + off
                    except (IndexError, ValueError):
                        continue
            return away

    def ram_boost(s, now, me, v, b, act, splat=False):
        """The boost into a man close ahead (a Ghost or Chopper, vehicles.BOOSTS; the player's Chopper and Ghost boosts
        Avalanche: 6 of 7 Chopper boosts with a man ahead, 4 under 6 u, held 0.6-1.2 s, median 0.83; his one Ghost boost
        from 9 u, a kill): inside BOOST_R and BOOST_CONE of the nose, held BOOST_HOLD, then not for BOOST_EVERY. Sent as
        the vehicle's second input (fire2): in Reach Bot.boost puts it out as +0x3C; Halo 3 through its decoded "fire2"
        (maps/_inputs/h3.json, master 86f0e19); Halo 2 and the rest: noted, not sent where it is not decoded."""
        k = vehicles.kind_of(v["kind"]) if v else None
        if k not in vehicles.BOOSTS or s.p.tier == "novice":
            return
        if splat and k == "ghost":
            # (custom, Nov 14) a Ghost's run over a man: held down from GHOST_SPLAT_BOOST_R the whole run, not tapped
            d = (b.pos - me.pos).flat()
            off = abs(wrap(math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x) - s.heading(me, v)))
            on = now - getattr(s, "splat_boost_t", -9.0) < 0.2       # (held last tick: the wider cone keeps it)
            if d < GHOST_SPLAT_BOOST_R and off < BOOST_CONE * (2.0 if on else 1.0):
                if not on:
                    s.note("vehicle: boost into him (held)")
                s.splat_boost_t = now
                act.fire2 = True
            s.boost(act)
            return
        if now < getattr(s, "boost_until", 0.0):
            act.fire2 = True
        else:
            d = (b.pos - me.pos).flat()
            off = abs(wrap(math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x) - s.heading(me, v)))
            if d < BOOST_R and off < BOOST_CONE and now >= getattr(s, "boost_next", 0.0):
                s.boost_until, s.boost_next = now + BOOST_HOLD, now + BOOST_EVERY
                act.fire2 = True
                s.note("vehicle: boost into him")
        s.boost(act)

    def reach_shot_speed(s, kind):
        """(custom, Nov 15) A Reach driver's own shot speed where it is not its gun's: the Ghost's bolts, the Banshee's
        bomb while it is selected (Bot.fuel_rod); None elsewhere."""
        if s.game != "reach":
            return None
        if kind == "ghost":
            return REACH_GHOST_BOLT
        if kind == "banshee" and (getattr(s, "rod", None) is not None or s.reach_bomber()):
            return REACH_BOMB_SPEED
        return None

    def fuel_rod(s, now, act):
        """A Banshee's bomb (Reach's fuel rod), cycled to like a secondary (can_cycle: Halo 4, Reach): the cycle press,
        then one shot of the main trigger, then the cycle back to the cannons, timed as a player's (Reach's key 1 pairs;
        Halo 4's the same: the shot ~0.5 s after the press, a tap, the cycle back ~1 s on); no cannon fire while it is
        selected. Run
        every tick from drive until it is back on the cannons, whatever the run is doing (a fight lost mid-way still
        cycles back)."""
        r = getattr(s, "rod", None)
        # (custom, Nov 25, the owner: "Make it to where the bomb is always selected? And just calculate the recharge
        # rate as normal so its always ready?") a Reach Banshee's pilot, who never fires its cannons, selects the bomb
        # once (bomb_sel: when; cleared at each boarding, Bot.drive) and leaves it selected: its shot goes the tick a man
        # is under its aim with the recharge done (rod_next), no cycle press and 0.25 s before it, none back after
        kept = s.bomb_kept()
        sel = getattr(s, "bomb_sel", None) if kept else None
        if kept and sel is None and (r is None or r[0] == "to") and now - getattr(s, "seat_since", now) > 1.0:
            act.cycle, s.bomb_sel = True, now
            s.note("air: the bomb selected, kept")
            if r is not None:
                r[1] = now                               # (its shot's clock from the press, as before)
            return
        if r is None:
            return
        k = now - r[1]
        act.fire = False
        _, fire_at, shot, back = fuelrod_times(s.game)     # (custom, Nov 15: Reach's controller rhythm)
        if r[0] == "to":
            if kept and sel is None:
                return                               # (just boarded: its press comes above)
            act.cycle = k < 1e-6 and not kept        # (the press, on the tick it started)
            ready = now - sel >= fire_at if kept else k >= fire_at
            on_man = isinstance((getattr(s, "air_run", None) or [None, None])[1], int)   # (not a room bomb)
            if ready and on_man and s.reach_bomber() and not s.bomb_lined(act):
                # (custom, Nov 20) a Reach bomber's shot waits for a man under its aim again (bomb_lined), up to
                # AIR_BOMB_HOLD s; none by then: back on the cannons unfired, the bomb kept. The owner, live Boneyard:
                # "the third shot was a miss because he shot right as he flicked his aim away"
                if k >= (0.0 if kept else fire_at) + AIR_BOMB_HOLD:
                    act.cycle, s.rod, s.rod_next = not kept, None, now
                    s.note("air: off him before the shot, the bomb kept")
                return
            if ready:
                r[:] = ["shot", now]
                act.fire = True
        elif r[0] == "shot":
            act.fire = k < shot
            if k >= shot:
                if kept:
                    s.rod = None                     # (it stays selected)
                else:
                    r[:] = ["back", now]
        elif kept:
            s.rod = None
        elif k >= back:
            act.cycle, s.rod = True, None            # back on the cannons

    def kept_bomb_aim(s, now, me, tid, b, h):
        """(custom, Nov 29, the owner: "Bots arent using the banshee bomb anymore ... Fix it") A kept bomb ready (bomb_sel,
        no shot under way, rod_next passed), the run on its man inside the bomb's reach (REACH_BOMB_R) with a line and
        AIR_BOMB_HOLD_H u under it: the view the run aimed at him stays through the guards (Bot.think, as bomb_up's does
        for a bomb being selected), AIR_BOMB_AIM_KEEP_S at most a man, then the guards win AIR_BOMB_AIM_REST s at least.
        Live Breakneck 20261129-144004: with the man at 6-18 u the view was off him 13 s of bot 7's ride and 6 s of bot 6's,
        turned by "wall ahead" / "too near something" after the run aimed it; the guard on the nose covered only rod "to",
        which a kept bomb never has, so air_snap_bomb's view check failed with no note (5 bombs in 148 s of flying)."""
        if not (s.bomb_kept() and getattr(s, "bomb_sel", None) is not None and getattr(s, "rod", None) is None
                and now >= getattr(s, "rod_next", 0.0) and isinstance(tid, int) and h >= AIR_BOMB_HOLD_H):
            return False
        lo, hi = REACH_BOMB_R
        if not lo <= dist(me.pos, b.pos) <= hi or not s.air_line_clear(now, me, b.pos):
            return False
        on = getattr(s, "bomb_aim_on", None)
        if on is None or on[0] != tid or now - on[1] > AIR_BOMB_AIM_KEEP_S + AIR_BOMB_AIM_REST:
            on = s.bomb_aim_on = (tid, now)
        return now - on[1] <= AIR_BOMB_AIM_KEEP_S

    def air_vel(s, now, me):
        """(custom, Dec 1) A Reach Banshee pilot's own velocity from its places over AIR_VEL_WINDOW (kept each tick by
        air_snap_bomb), not me.vel: a rider's is its vehicle's move between two reads x 30 (tools/live_bots.py), 0 on a
        re-read and up to 2.3x after a long gap. Live Renegade 20261201-195932: me.vel over 12 u/s on 18% of its pilots'
        rows, its places on 1%. me.vel until AIR_VEL_WINDOW / 2 of places is kept."""
        h = getattr(s, "air_vel_hist", None)
        if h is None or (h and (now < h[-1][0] or now - h[-1][0] > AIR_VEL_GAP)):
            h = s.air_vel_hist = []
        if not h or h[-1][0] < now:
            h.append((now, me.pos))
        while len(h) > 2 and now - h[1][0] >= AIR_VEL_WINDOW:
            h.pop(0)
        t0, p0 = h[0]
        if now - t0 < AIR_VEL_WINDOW * 0.5:
            return me.vel
        return (me.pos - p0) * (1.0 / (now - t0))

    def air_view_note(s, now, act):
        """(custom, Dec 1) A Reach Banshee pilot's view after every guard (air_snap_bomb, each tick), for air_view_turn."""
        h = getattr(s, "air_view_hist", None)
        if h is None or (h and (now < h[-1][0] or now - h[-1][0] > AIR_VEL_GAP)):
            h = s.air_view_hist = []
        if h and h[-1][0] == now:
            h[-1] = (now, act.yaw, act.pitch)
        else:
            h.append((now, act.yaw, act.pitch))
        while len(h) > 2 and now - h[1][0] >= AIR_VEL_WINDOW:
            h.pop(0)

    def air_view_turn(s, now):
        """(custom, Dec 1) How fast the pilot's view turns (rad/s) over about AIR_VEL_WINDOW (air_view_note), or None
        with under half that kept."""
        h = getattr(s, "air_view_hist", None)
        if not h or now - h[0][0] < AIR_VEL_WINDOW * 0.5:
            return None
        t0, y0, p0 = h[0]
        _, y1, p1 = h[-1]
        return math.hypot(wrap(y1 - y0), p1 - p0) / (now - t0)

    def bomb_kept(s):
        """(custom, Nov 25) A Reach Banshee's pilot that keeps its bomb selected (fuel_rod): the cycle decoded."""
        return s.reach_bomber() and bool(getattr(s, "can_cycle", False))

    def bomb_lined(s, act):
        """(custom, Nov 20) An enemy on foot within REACH_BOMB_R under the view (act's yaw / pitch) within BOMB_GUN_R
        of his feet, by the pilot's last snapshot (s.air_snap); True when there is no snapshot to judge by."""
        snap = getattr(s, "air_snap", None)
        me = snap.player(s.id) if snap is not None else None
        if me is None:
            return True
        # (custom, Nov 25) a man in a vehicle too (the run's own man was one on 12 of live Spire 20261125-175509's 18
        # runs: never "lined", the bomb never let go), and from AIR_BOMB_NEAR on: selected at 6 u in a dive it is
        # 0.25 s and 3-4 u nearer when its shot comes
        hi = REACH_BOMB_R[1]
        o = eye(me)
        for e in snap.players:
            if e.team == me.team or not e.alive:
                continue
            d = dist(me.pos, e.pos)
            if not AIR_BOMB_NEAR <= d <= hi:
                continue
            ya, pa = angles_to(o, s.bomb_lead(o, e.pos, game_vel(e)))
            r = math.atan2(BOMB_GUN_R, max(d, 1.0))
            if abs(wrap(ya - act.yaw)) < r and abs(pa - act.pitch) < r:
                return True
        return False

    def bomb_lead(s, origin, pos, vel):
        """(custom, Nov 26) Where a Reach Banshee pilot's bomb goes for a man at pos walking at vel: his feet plus his
        walk over the bomb's flight (REACH_BOMB_SPEED) and the ~0.05 s to the shot, at most AIR_BOMB_LEAD_CAP u. The
        owner's 12 bomb kills (live Boneyard 20:45): his crosshair a median 0.59 s of the man's walk ahead (the bomb's
        flight 0.36-0.77 s). Vexloo's 11 bombs at 21:12 went at the feet (Legendary/Demon aim has no lead, profiles):
        he walked 1.1-1.7 u in the flight, the bomb 1.2-2.4 u behind him, 1 kill. pos as given off a Reach bomber."""
        if s.game != "reach" or not s.reach_bomber() or vel is None:
            return pos
        t = dist(origin, pos) / REACH_BOMB_SPEED + 0.05
        lx, ly = vel.x * t, vel.y * t
        n = math.hypot(lx, ly)
        if n > AIR_BOMB_LEAD_CAP:
            lx, ly = lx * AIR_BOMB_LEAD_CAP / n, ly * AIR_BOMB_LEAD_CAP / n
        return pos + Vec(lx, ly, 0.0)

    def patrol_point(s, me):
        """Where a vehicle goes when its trip is over and it cannot get out: the latest enemy it knows of, else the
        objective (when far), else a roam point."""
        known = [b for k, b in s.per.beliefs.items() if isinstance(k, int)]
        if known:
            return max(known, key=lambda b: b.t).pos
        p = s.objective_point(me)
        return p if p is not None and dist(me.pos, p) > 10.0 else s.roam(me)

    @staticmethod
    def dry(me):
        """Every gun this player carries is known to be empty."""
        return bool(me.ammo) and all(a == 0 for a in me.ammo)

    def rearm_point(s, me, snap):
        """Where to get a loaded gun: the nearest loose weapon (dropped by the dead or on its
        spawn) when all guns are dry, or a better one close by when the gun in hand is low."""
        if not snap.ground_weapons or not me.ammo:
            return None
        # low: under 6 rounds and under half the most this bot has held of that gun. Not under 6 alone: the rockets
        # carry 2 + 4, so a bot that just took them was "low", went back for its own dropped magnum and swapped them
        # away, then took the rockets again, four swaps a second
        i = me.weapons.index(me.weapon) if me.weapon in me.weapons else -1
        held = me.ammo[i] if 0 <= i < len(me.ammo) else -1
        top = s.__dict__.setdefault("ammo_max", {})
        if held >= 0:
            top[me.weapon] = max(top.get(me.weapon, 0), held)
        # Even one remaining sniper round is worth keeping. Do not seek a
        # replacement just because it is low; an empty sniper still rearms normally.
        if me.weapon == "sniper" and held > 0:
            return None
        main_dry = s.game == "h4" and s.main_dry(me)          # (custom, Nov 9: MAIN_DRY_R)
        low = s.dry(me) or main_dry or (0 <= held < 6 and held < 0.5 * top.get(me.weapon, 0))
        if not low:
            return None
        reach = 60.0 if s.dry(me) else MAIN_DRY_R if main_dry else 12.0
        # a spot tried without getting anything (someone took it, or it gives nothing) waits
        skip = getattr(s, "rearm_skip", {})
        now = snap.time
        tried = getattr(s, "rearm_at", None)
        total = sum(a for a in me.ammo if a > 0)
        if tried and dist(me.pos, tried[0]) < 1.5:
            if total > tried[2]:
                s.rearm_at = None                      # it worked
            elif now - tried[1] > 3.0:
                skip[(round(tried[0].x), round(tried[0].y))] = now + 30.0
                s.rearm_skip, s.rearm_at = skip, None
        near = [(dist(me.pos, q), q) for n, q in snap.ground_weapons
                if n not in ("flag", "ball", "none") and skip.get((round(q.x), round(q.y)), 0.0) <= now]
        near = [x for x in near if x[0] < reach]
        if not near:
            return None
        q = min(near, key=lambda x: x[0])[1]
        if dist(me.pos, q) < 1.5 and (not getattr(s, "rearm_at", None) or dist(s.rearm_at[0], q) > 0.5):
            s.rearm_at = (q, now, total)               # standing on it now: see if ammo comes
        return q

    def upgrade_point(s, me, snap, reach=10.0):
        """A loose gun within reach that makes what it carries worth more (range classes: loadout_value), into a free
        slot or in place of the gun gun_to_drop would throw away (late: "to walk past a battle rifle without batting
        an eye is kind of crazy"; this only looked with both slots full, and 93% of the time a bot carried just its
        AR). Where it lies, or None. Spots tried without a change wait (rearm_skip)."""
        if not snap.ground_weapons:
            return None
        if s.p.map_iq < 0.15:
            reach = ON_THE_WAY        # Easy: only a gun it all but walks over
        inv = [w for w in me.weapons if w not in ("none",)]
        ammo = [me.ammo[i] if i < len(me.ammo) else -1 for i in range(len(inv))]
        have = loadout_value(inv, s.rank, s.game)
        minimum_gain = UPGRADE_GAIN_GAME.get(s.game, UPGRADE_GAIN)
        skip = getattr(s, "rearm_skip", {})
        rest = s.swap_rested(me, snap)
        best = None
        for n, q in snap.ground_weapons:
            if (n in ("flag", "ball", "none", "unknown") or n in inv or abs(q.z - me.pos.z) >= 1.0
                    or skip.get((round(q.x), round(q.y)), 0.0) > snap.time or any(dist(q, p) < 2.5 for p in rest)):
                continue
            d = dist(me.pos, q)
            if d >= reach:
                continue
            keep = inv if len(inv) < 2 else [w for k, w in enumerate(inv) if k != s.drop_slot(inv, ammo, n)]
            gain = loadout_value(keep + [n], s.rank, s.game) - have
            if (s.game in NEEDLE_OVER_DMR and n == "needle_rifle" and "dmr" in inv and "dmr" not in keep
                    and not any(m in NEEDLE_YIELDS_TO and dist(me.pos, p) < reach for m, p in snap.ground_weapons)):
                gain = max(gain, NEEDLE_SWAP_GAIN)          # (custom, Nov 12: the Needle Rifle for its DMR)
            if (n in OVER_AR_GUNS and "assault_rifle" in inv and "assault_rifle" not in keep
                    and not any(m not in OVER_AR_GUNS and (m in NEEDLE_YIELDS_TO or s.rank(m) >= 4.0)
                                and dist(me.pos, p) < reach for m, p in snap.ground_weapons)):
                gain = max(gain, minimum_gain + OVER_AR_MARGIN)   # (custom, Nov 12: OVER_AR_GUNS for its AR)
            if (s.game in POWER_PICKUP_GAMES and s.power_gun(n)
                    and not any(s.power_gun(w) for w, a in zip(inv, ammo) if a != 0)):
                gain = max(gain, minimum_gain + OVER_AR_MARGIN)   # (custom, Nov 12: a power gun, none carried)
            if gain > minimum_gain and (best is None or gain - 0.01 * d > best[0]):
                best = (gain - 0.01 * d, q, n)
        if best is None:
            return None
        s.pickup_gun = (best[1], best[2])     # what lies there (gun_to_drop)
        if dist(me.pos, best[1]) < 1.5:
            s.upgrade_at = (best[1], tuple(me.weapons))     # standing on it: a swap here rests the spot (swap_rested)
        return best[1]

    def skip_dead_spots(s):
        """(custom, Nov 10) Spots DEAD_SPOT_FAILS waits came to nothing at, any bot's: skipped by this bot for the match."""
        name = (s.map or {}).get("name")
        skip = s.__dict__.setdefault("rearm_skip", {})
        for (m, spot), n in DEAD_SPOTS.items():
            if m == name and n >= DEAD_SPOT_FAILS:
                skip[spot] = math.inf

    def power_gun(s, w):
        """(custom) A power gun for the pickup rules: rank POWER_PICKUP_RANK and up; in Reach NEEDLE_YIELDS_TO too. (Not
        Halo 4's Shotgun, 3.4: "a shotgun is not taken over the AR either", the playtest note at DMR_OVER_AR, and
        test_reach_loadout's Halo 4 case)"""
        return s.rank(w) >= POWER_PICKUP_RANK or (s.game == "reach" and w in NEEDLE_YIELDS_TO)

    def swap_rested(s, me, snap):
        """Spots where this bot swapped guns in the last 20 s (the gun it dropped lies there now): no upgrade from them.
        Live Spire match 230700: a bot swapped its pistol for the guns at its feet and back ten times in a second,
        leaving a pile ("theres just floating knives"); the upgrade test saw its own dropped gun as the next upgrade."""
        rest = [r for r in getattr(s, "swap_rest", []) if r[1] > snap.time]
        last = getattr(s, "upgrade_at", None)
        if last is not None and tuple(me.weapons) != last[1]:
            if dist(me.pos, last[0]) < 2.0:
                rest.append((last[0], snap.time + 20.0))
            s.upgrade_at = None
        s.swap_rest = rest
        return [p for p, _ in rest]

    def drop_slot(s, inv, ammo, new=None):
        """The slot to give up for a new gun: an empty gun first, else the one whose loss leaves the loadout worth the
        most (with the new gun, when known)."""
        def kept(k):
            return loadout_value([w for i, w in enumerate(inv) if i != k] + ([new] if new else []), s.rank, s.game)

        def dmr_rule(k):            # (DMR_OVER_AR: never the DMR for an AR; for a DMR, the AR goes first)
            if s.game in NEEDLE_OVER_DMR and new == "needle_rifle":
                return -1 if inv[k] == "dmr" else 0         # (custom, Nov 12: the DMR goes for a Needle Rifle)
            if new in OVER_AR_GUNS and "assault_rifle" in inv:
                return -1 if inv[k] == "assault_rifle" else 0   # (custom, Nov 12: the AR goes, OVER_AR_GUNS)
            if s.game not in DMR_OVER_AR:
                return 0
            return 1 if inv[k] == "dmr" and new == "assault_rifle" else -1 if inv[k] == "assault_rifle" and new == "dmr" else 0
        return min(range(len(inv)), key=lambda k: (ammo[k] != 0, dmr_rule(k), -kept(k)))

    def best_item(s, now, me):
        """Power weapons and powerups by map knowledge. A bot with no map knowledge only grabs
        what it walks past; a top bot knows every spawn and times the respawns (its estimate is
        off by a few seconds, more for weaker bots)."""
        from .equipment import PICKUP_RANK
        best = None
        for i, it in enumerate(s.map.get("items", [])):
            # (a powerup it has no use for, overshielded already, is still taken for denial when the team plays safe:
            # EQP-03, "an unused overshield in our hands is better than a used one in theirs")
            deny = it["kind"] == "powerup" and getattr(s, "posture", 0.5) <= 0.3 and dist(me.pos, it["pos"]) < 15.0
            if it["name"] == me.weapon or (it["kind"] == "powerup" and me.shield > 1.0 and not deny):
                continue
            if it["kind"] == "equipment" and PICKUP_RANK.get(me.equipment, 0) >= PICKUP_RANK.get(it["name"], 0):
                continue      # one slot: a second item drops the first; never swap down (guide 08)
            if not it.get("reachable", True) or now < s.item_skip.get(i, 0.0):
                continue      # on a rock nobody can climb, or we stood on its spot and got nothing
            d = dist(me.pos, it["pos"])
            back = s.item_timers.get(i, 0.0)
            if back not in s.item_err.setdefault(i, {}):
                s.item_err[i] = {back: s.rng.gauss(0, 8.0 * (1.0 - s.p.map_iq) + 1.0)}
            eta = d / 2.3
            up_by_arrival = back + s.item_err[i][back] <= now + eta
            if s.p.map_iq < 0.15:
                # Easy knows no weapon spawns: only a gun it can see lying right in front of it, on its way: it never
                # goes out of its way for one ("easy bots do not plan, they just move mindlessly towards the shiny
                # light"; it went up to 8 u for one)
                if d < ON_THE_WAY and back <= now and s.T().los(eye(me), it["pos"] + Vec(0, 0, 0.2)):
                    score = 0.9
                else:
                    continue
            elif up_by_arrival:
                score = 0.3 + 0.9 * s.p.map_iq * it["value"] - d / 120.0
                if me.weapon == "pistol" and it["kind"] == "weapon":
                    score += 0.15
                # guide 08 powerup priority: camo for flankers and snipers, the overshield before a
                # push (posture high), speed for a runner
                if it["name"] == "camo" and s.p.personality in ("flanker", "sniper"):
                    score += 0.25
                if it["name"] == "overshield":
                    score += 0.3 * (getattr(s, "posture", 0.5) - 0.5)
                # who it goes to (PU-01 / PU-02, H3-ASS-07, REACH-CTF-03): the overshield to the bot who contests the
                # objective next (the runner, the hunter), camo to the runner (flag sneak, bomb planter; snipers above)
                if it["name"] == "overshield" and s.order.role in ("runner", "hunter"):
                    score += 0.25
                if it["name"] == "camo" and s.order.role in ("runner", "sneak"):
                    score += 0.25
                if deny:
                    score += 0.3
                if it["name"] == "speed_boost" and s.order.role == "runner":
                    score += 0.3
            else:
                continue
            if best is None or score > best[1]:
                best = (it["pos"], score)
        return best

    def walk_target(s, now, me, act):
        """(upstream 0.3.0, build 20261112-1507) WALK_FIRE: the man to shoot on the way (the nearest in view within
        WALK_FIRE_CONE of the walk and in the gun's reach, max(its band's far end, CLOSE_FIGHT_R), or the man hurting it
        now at any range), None for none. Not carrying (no gun), not in a seat, not with a sword or hammer (that is a run
        at him), not a man last seen over 0.3 s ago or behind glass (fight goes round for those, and that walk is not
        this one). (custom, Nov 24) Never Demon, Noble or Mythic (profiles.demon_rules: on_way_target is theirs), nor
        with every gun dry (as vehicle_way_target)."""
        if (not WALK_FIRE or profiles.demon_rules(s.p) or me.has_flag or me.vehicle not in (None, -1)
                or me.weapon in LUNGE or me.weapon in (None, "", "none") or s.dry(me)):
            return None
        heading = act.yaw + math.atan2(act.strafe, act.forward) if math.hypot(act.forward, act.strafe) > 0.3 else act.yaw
        reach = max(WEAPON_RANGE.get(me.weapon, (5.0, 25.0))[1], CLOSE_FIGHT_R)
        hurt = getattr(s.per, "attacker_id", None) if now - getattr(s.per, "attacker_t", -9.0) < 1.5 else None
        glass = getattr(s, "glassed", {})
        best = None
        for k in s.per.visible_enemies():
            b = s.per.beliefs.get(k)
            if b is None:
                continue
            d = dist(me.pos, b.pos)
            if (now - s.per.last_seen.get(k, -9.0) > 0.3 or k in glass
                    or abs(wrap(angles_to(me.pos, b.pos)[0] - heading)) > WALK_FIRE_CONE or (d > reach and k != hurt)):
                continue
            if best is None or d < best[0]:
                best = (d, k)
        return best[1] if best else None

    def walk_fire(s, now, dt, me, snap, act, nav):
        """(upstream 0.3.0, build 20261112-1507) WALK_FIRE: aim and fire at walk_target as a fight does (fight: its aim,
        trigger, grenade and melee) and keep the walk it was on (the same way over the ground, whatever way it now faces;
        no crouch, no sprint while firing). The fight's own state (engaged_since: its strafe, grenade and press draws)
        carries over while it stays on one man."""
        tid = s.walk_target(now, me, act)
        if tid is None:
            s.walk_fire_on = None
            return False
        c, sn = math.cos(act.yaw), math.sin(act.yaw)
        mx, my = c * act.forward - sn * act.strafe, sn * act.forward + c * act.strafe      # (strafe + = left)
        on = getattr(s, "walk_fire_on", None)
        s.engaged_since = on[1] if on is not None and on[0] == tid and now - on[2] < 0.5 else None
        s.fight(now, dt, me, snap, tid, act, nav)
        s.walk_fire_on = (tid, s.engaged_since, now)
        c, sn = math.cos(act.yaw), math.sin(act.yaw)
        act.forward, act.strafe = c * mx + sn * my, -sn * mx + c * my
        act.crouch = act.sprint = False
        return True

    def fight(s, now, dt, me, snap, tid, act, nav):
        b = s.per.beliefs.get(tid)
        if not b:
            return
        if s.engaged_since is None:
            s.engaged_since = now
            # weak players often stand and shoot; Normal and up never
            s.strafing = s.p.tier != "novice" or s.rng.random() < s.p.strafe
            s.plant = s.rng.random() < PLANT           # this fight, standing for the long shots (fight)
            # open this fight with a grenade? Decided once per fight by style and tactics (Legendary: Grenadier about
            # 86%, Rusher 45%, Camper 27%, Sniper 18%). Rolled every tick of the opening 0.6 s it came out for nearly
            # everyone (99 / 91 / 75%), so the Grenadier did not stand out (tools/style_report.py)
            s.nade_open = s.rng.random() < min(1.0, s.p.grenades * 1.6 * (0.5 + 0.5 * s.p.tactics))   # (1.3 to)
            # this fight, walking in on him in the gun's band (press_on; profiles.PRESS: Legendary every fight, Heroic
            # half, no draw for the others)
            press = profiles.PRESS.get(s.p.tier, 0.0)
            s.press_fight = press >= 1.0 or (press > 0.0 and s.rng.random() < press)
        d = dist(me.pos, b.pos)
        target = snap.player(tid)
        parts = getattr(s.per, "target_parts", {}).get(tid)
        fixed_high = profiles.fixed_high(s.p)
        chest_only = fixed_high and me.weapon == "assault_rifle"
        h4 = parts is not None and h4_demon_fire(s.p, s.game, me, target)   # (Halo 4 Demon: h4_demon_fire)
        direct_fire = h4 or (parts is not None and reach_demon_direct_fire(s.p, s.game, me, target))
        head_only = ((fixed_high or percentage_sniper(s.p, me)) and not chest_only and target is not None
                     and me.vehicle == -1 and target.vehicle == -1
                     and me.weapon not in SPLASH and me.weapon not in CHARGE and me.weapon not in LUNGE)
        if target is not None and (head_only or parts is not None):
            if direct_fire:
                # A covered preferred part must not veto a clear shot at the other part.
                chest_clear = s.line_clear(now, me, tid, snap, head=False)
                head_clear = s.line_clear(now, me, tid, snap, head=True)
                if h4 and now < getattr(s, "rider_dry", {}).get(tid, 0.0):
                    chest_clear = head_clear = False     # (a rider our rounds did not reach: held off, dry_part)
                if h4:
                    # Halo 4: rifles at the head, automatics and the shotgun at the body; the clear one if one is covered
                    head = head_clear and (not chest_clear or h4_wants_head(me, target))
                else:
                    head = head_clear and (not chest_only or not chest_clear)
                flip = getattr(s, "part_flip", None)
                if flip is not None and flip[0] == tid and now < flip[2] and (head_clear if flip[1] else chest_clear):
                    head = flip[1]               # the other part, the one fired at went dry (dry_part)
                can_learn_block = chest_clear and head_clear
                glassed = s.__dict__.setdefault("glassed", {})
                if any(parts) and not (chest_clear or head_clear):
                    glassed.setdefault(tid, now)
                else:
                    glassed.pop(tid, None)
            elif head_only:
                head = True
                can_learn_block = bool(parts and all(parts))
            else:
                chest_clear = s.line_clear(now, me, tid, snap, head=False)
                head_clear = s.line_clear(now, me, tid, snap, head=True)
                head = not chest_only and head_clear and (target.shield <= 0.0 or not chest_clear)
                can_learn_block = chest_clear and head_clear
            nflip = getattr(s, "part_flip", None)
            if (profiles.fixed_noble(s.p) and me.weapon in PRECISION and target.vehicle in (None, -1)
                    and not (nflip is not None and nflip[0] == tid and now < nflip[2])):
                # (custom, Nov 20) Noble's learned part (brain/noble.py part): while his shield holds, the part its shots
                # land on more in this band; the head once it is down
                n_open = head_only and not direct_fire     # (head_only: no line test made, both taken as open)
                head = noble.part(getattr(s, "game", None), me.weapon, d, target.shield > 0.05, head,
                                  True if n_open else chest_clear, True if n_open else head_clear, s.rng)
            s.shot_part = (tid, head)
            s.noble_point = None
            if (profiles.fixed_noble(s.p) and direct_fire and not h4 and not (chest_clear or head_clear)
                    and getattr(s.T(), "point_los", None) is not None):
                # (custom, Nov 22, the owner: "shoot at any part of the spartans model it sees") neither the head nor
                # the chest has a shot: the first part of him that has one (NOBLE_BODY: shoulders, hips, legs, feet)
                T = s.T()
                bp = noble_body_point(me, target, lambda a_, p_: T.point_los(a_, p_))
                if bp is not None:
                    s.noble_point = (tid, now, bp[1], bp[2])
                    s.note(f"noble: his {bp[0]} shows, on it")
            if profiles.fixed_noble(s.p) and direct_fire and not h4 and me.weapon in NOBLE_MISS_GUNS:
                miss = s.noble_opener_miss(now, me, target, tid, head)
                if miss is not None:
                    s.noble_point = (tid, now, miss[0], miss[1])     # (custom, Nov 23: the opener goes just wide)
            part_key = (tid, head, crouched(target), getattr(s, "noble_point", None) is not None)
            if getattr(s.aim, "part_key", None) != part_key:
                s.aim.flick = None
                s.aim.part_key = part_key
            if can_learn_block:
                s.dry_fire_check(me, target, tid)
            else:
                getattr(s, "dry_shots", {}).pop(tid, None)
        else:
            s.dry_fire_check(me, target, tid)
            head = s.aim_head(now, me, target, tid)
        aim_at = (s.weak_point(me, tid, b, snap, me.weapon)
                  if target is not None and target.vehicle != -1 and me.weapon in VEHICLE_KILLERS else b.pos)
        ray = live_head_ray(me, target) if head else None
        if h4:
            ray = h4_ray(me, target, head, lead=True)
        elif direct_fire:
            # (Reach Demon: led one tick, lead_ray; Legendary's protected head point stays as it was)
            ray = lead_ray(me, target, head_solution(me, target) if head else chest_solution(me, target),
                           getattr(s.aim, "noble_lead", None))
            npt = getattr(s, "noble_point", None)
            if npt is not None and npt[0] == tid and npt[1] == now:
                ray = lead_ray(me, target, (eye(me), body_point(me, target, npt[2], npt[3])),
                               getattr(s.aim, "noble_lead", None))     # (Noble: the part of him that shows)
        if (ray is None and s.game == "h4" and target is not None and target.vehicle not in (None, -1)
                and me.vehicle in (None, -1)):
            # (custom: Halo 4, every tier on foot at a rider: from our real view to his real head or chest, or to his
            # vehicle's body with a gun that kills vehicles; the tier's own error, lead and pace stay. h4_aim_point)
            tp = h4_aim_point(target, snap, me.weapon, head, me)
            if tp is not None:
                ray = (h4_origin(me, snap), tp)
        act.yaw, act.pitch = s.aim.step(now, dt, me, tid, aim_at, b.vel, head, crouched=crouched(target),
                                     precise=percentage_sniper(s.p, me) and target is not None and target.vehicle == -1,
                                     origin=ray[0] if ray else None, target_point=ray[1] if ray else None,
                                     protected=head_only and profiles.fixed_high(s.p))
        s.att = ["aim", tid, round(b.pos.x, 1), round(b.pos.y, 1)]
        lo, hi = WEAPON_RANGE.get(me.weapon, (5.0, 25.0))
        to = (b.pos - me.pos).norm()
        fwd = 1.0 if d > hi else (-0.7 if d < lo else 0.0)
        unseen = now - s.per.last_seen.get(tid, -9.0)
        # the sword or hammer runs into him, in reach too: at 1.5 u a sword bot stopped in its band and strafed full
        # stick while the AR man it charged killed it (The Pit 199.95-200.19 s: forward 0, strafe 1.0, one press)
        rush = me.weapon in LUNGE and d > 0.5
        # a CTF defender fights from its post: it does not close on a man outside the area round it, nor chase one who
        # broke sight out there. One carrying our flag is chased
        # (Infection too: survivors hold their room; not the infected: an ambush ends when the prey shows. Held, Flood at
        # their corners stood 8 u from a survivor they fought, never closing: a Ragnarok playtest 590.6 s, a
        # survivor left alive far too long)
        hold = (s.order.role == "defender" and s.order.point is not None
                and (snap.mode == "ctf" or (snap.mode == "infection" and me.weapon not in LUNGE))
                and dist(b.pos, s.order.point) > DEFEND_HOLD and not (target is not None and target.has_flag))
        post = s.slayer_post(snap)
        if post is not None and me.weapon not in LUNGE and me.weapon not in ("shotgun", "scattershot"):
            # (custom, Nov 10) a Team Slayer post on high fights from there: no walk in or down on a man off it (ANCHOR_R,
            # under its floor), and back to it when he breaks sight. A sword or a shotgun still closes
            hold = hold or (b.pos - post).flat() > ANCHOR_R or b.pos.z < post.z - ANCHOR_DZ
        s.pushing = s.push_in(me, b, target, snap, d, lo) if not hold else False
        if s.pushing:
            fwd = 1.0
        s.pressed_in = not s.pushing and not hold and fwd == 0.0 and s.press_on(me, b, target, snap, d, unseen)
        if s.pressed_in:
            fwd = 1.0              # intent to kill: in band, walk in on him while strafing (not stand and trade)
        if s.keep_off(me, target, d):
            fwd = -1.0             # out of his sword's lunge or hammer's swing, shooting (guide 03 counter-sword: keep
            s.pushing = False      # away and shoot the head on his way in; audit JUG-02: hunters out of hammer reach)
        # a shotgun against a sword or hammer holds its ground and lets him come into its reach: walking in on him met his
        # lunge first (Wraparound Flood, Nov 6: survivors closed on the Flood 44% of the time, 0 shots at 3-10 u)
        braced = me.weapon in ("shotgun", "scattershot") and target is not None and target.weapon in LUNGE
        if braced:
            s.pushing = s.pressed_in = False
        if hold or braced:
            fwd = min(fwd, 0.0)
        # seen through a window that stops rounds (Terrain.shot_los): no shot from here, so go round as for a man out
        # of sight (standing to trade aim through bullet-proof glass is no fight)
        glassed = now - s.glassed[tid] if tid in getattr(s, "glassed", {}) else 0.0
        away = max(unseen, glassed)
        if hold and unseen > 0.5:
            s.move_to(me, s.order.point, act, nav)      # back to the post, not after him
        elif away > 0.5 and s.p.tactics > 0.15 and not (me.weapon in SNIPERS and d < 25.0):
            # (a sniper does not chase round the corner: it holds the lane he comes back into, gun sense) he broke line
            # of sight: chase by the nav to where he went (a little along his last velocity); the straight run at the
            # wall he went behind lost him in 54% of live Lockdown fights (tools/fight_ends.py --map). A novice still
            # runs straight at where he was
            if profiles.demon_rules(s.p) and unseen > 0.5 and not hold:
                # Demon: no chase into his bait (corner_plan), and the chase goes where he got to (anticipate)
                how, point = s.corner_plan(now, me, b, target, tid, d, unseen, snap)
                if how == "hold" and (point - me.pos).flat() < 0.5:
                    s.steer(me, me.pos, act, False)      # in place: strafing below, aim on the corner
                else:
                    s.move_to(me, point, act, nav)
                s.note({"hold": "corner: hold the angle", "swing": "corner: swing wide"}.get(how, "corner: push"))
            else:
                s.move_to(me, b.pos + b.vel * min(1.0, unseen), act, nav)
            if glassed > 0.5:
                s.note("shot obstructed: go round" if direct_fire else "seen through glass: go round")
        elif rush and not hold:
            # the sword or hammer in hand: run him down by the nav (a straight line stopped at Construct's ledges, 144
            # "edge stop"s in one fight), aiming a little ahead of where he goes. Not across the open at a far man who
            # has us in his sights (sword_cover)
            s.move_to(me, s.sword_cover(now, me, b, target, d) or b.pos + b.vel * 0.4, act, nav)
        else:
            s.steer(me, me.pos + to * (10 * fwd) if fwd else me.pos, act, fwd != 0)
        nav_strafe = act.strafe               # (the nav's own side steering: a rush keeps it, below)
        # being shot right now? (shield or body dropped since last tick: with no shields, SWAT, only the body does)
        vitals = me.shield + me.health
        hit = vitals < getattr(s, "last_vitals", vitals) - 1e-3
        s.last_vitals = vitals
        if hit:
            s.hit_at = now
        under_fire = now - getattr(s, "hit_at", -9) < 0.8
        # Heroic and Legendary juke as soon as a man has them in his sights, before his shots land
        dodging = under_fire or (s.p.juke >= 0.5 and target is not None and aims_at(target, me, 0.15))
        if now >= s.next_strafe_flip:
            if dodging and s.rng.random() < s.p.juke:
                if s.noble_dodge(now, me, act, target):
                    pass        # (custom, Nov 22) Noble: the juke that has cost it least (noble_habits dodges)
                else:
                    # juke: irregular side steps to throw the shooter's aim off, mostly short, now and then a longer
                    # run (0.15-0.35 s steps before: the stop-start read as speed varying 0.31-0.41 to the player's
                    # 0.23)
                    s.strafe_dir = -s.strafe_dir if s.rng.random() < 0.85 else s.strafe_dir
                    # (0.22-0.45 / 0.45-0.8 s steps to: turned before they were up to speed, strafe 0.55 u/s)
                    s.next_strafe_flip = now + (s.rng.uniform(0.3, 0.55) if s.rng.random() < 0.75 else s.rng.uniform(0.55, 0.9))
                    if s.rng.random() < 0.15 * s.p.juke:
                        # crouch-juke: drops the head out of the crosshair (held: a one-tick crouch never showed)
                        s.crouch_until = now + s.rng.uniform(0.2, 0.45)
                    if s.rng.random() < STRAFE_PAUSE:
                        s.strafe_pause_until = now + s.rng.uniform(0.2, 0.4)    # a person's side to side has short stops
            else:
                s.strafe_dir = -s.strafe_dir if s.rng.random() < 0.8 else s.strafe_dir
                s.next_strafe_flip = now + s.rng.uniform(0.45, 1.0)
            # how far the stick goes this step: Reach's bots strafed full stick on 74% of their aim-on fight ticks,
            # 1.12 u/s across the line to the man, strafe 0.87-0.92 to the player's 0.70 (live Spire; 0.75 of the stick
            # models 0.77, logs/tmp/strafe_model.py). Other games as they were (Halo 2 SWAT's Legendary is right)
            s.strafe_mag = s.rng.uniform(0.5, 0.95) if s.game == "reach" else 1.0
            if s.strafing and s.rng.random() < STRAFE_JUMP * s.p.jump * (0.5 + s.p.jumpy):
                act.jump = True    # a strafe jump: a good player's fights are not all on the ground (the player jumps
                                   # 3.8 times a minute, Legendary bots 0.2-0.9: tools/fluidity.py)
        act.strafe = s.strafe_dir * getattr(s, "strafe_mag", 1.0) if (s.strafing or (dodging and s.p.juke > 0)) else 0.0
        if now < getattr(s, "strafe_pause_until", 0.0):
            act.strafe = 0.0
        if getattr(s, "plant", False) and (s.p.tier == "novice" or me.weapon in SNIPERS) and (
                not dodging or (d > 16.0 and not under_fire)) and d > (14.0 if me.weapon in PRECISION else 10.0):
            act.strafe = 0.0      # a person plants his feet for a shot at range nobody is answering (bots stood still
                                  # 2-10% of the time to the player's 13%, strafed 0.9 to his 0.7, live Spire; any
                                  # gun past 8 u since game 11, precision ones past 12)
        if rush:
            # running a man down: no side-stepping away from him (strafing ate the closing speed: sword users spent
            # 49-81% of their sword fights strafing), only a half-step juke while his shots land
            juke = 0.5 * s.strafe_dir if under_fire and s.p.juke > 0 else 0.0
            act.strafe = max(-1.0, min(1.0, nav_strafe + juke))
        if now < getattr(s, "crouch_until", 0.0):
            act.crouch = True
        if target is not None:
            moved = s.kit.fight_move(s, now, me, target, snap, act)   # armor lock: back off; dome: walk in
            if moved:
                s.notes.append(moved)
        # shoot only at a man we see (or saw a moment ago): the 2 s chase after losing him is for
        # closing in and re-acquiring, not for emptying the gun into the wall he went behind
        seen_now = now - s.per.last_seen.get(tid, -9.0) < 0.25
        # a looser trigger below Legendary (profiles.LOOSE): on where he went a moment longer, firing as the swing ends
        loose = profiles.LOOSE.get(s.p.tier) if profiles.LOOSE_AIM else None
        if s.p.extra and profiles.LOOSE_AIM:     # (Scaling difficulty's own, brain/scaling.py)
            loose = dict(follow=s.p.extra["loose_follow"], early=s.p.extra["loose_early"])
        if percentage_sniper(s.p, me) and target is not None and target.vehicle == -1:
            loose = None             # no difficulty-specific early/follow-through sniper error
        seen_fire = now - s.per.last_seen.get(tid, -9.0) < 0.25 + (loose["follow"] if loose else 0.0)
        # ... and a clear line to him now, or no shot: the grace above, the looser trigger's follow-through and a hit
        # through the level (Perception: the man shooting us counts as seen 1.5 s) emptied guns into the walls he went
        # behind. Grenades go on (the flush below)
        if direct_fire:
            clear = head_clear if head else chest_clear
            npt = getattr(s, "noble_point", None)
            if npt is not None and npt[0] == tid and npt[1] == now:
                clear = True                       # (custom, Nov 22: Noble's line to the part that shows, fight above)
            seen_now = s.per.last_seen.get(tid) == now
            seen_fire = seen_now and clear
        else:
            clear = s.line_clear(now, me, tid, snap)
            seen_fire = seen_fire and clear
        w = me.weapon
        # how close to the man the crosshair must be: his width at range; up close a spray or a spam lands with
        # the crosshair anywhere on him and a little off, so more shots beat careful ones. A Recruit's trigger
        # finger does not know that
        slack = (2.5 if w in AUTO else 1.6) if d < SHORT_BAND and s.p.tactics > 0.15 else 1.0
        on = (s.aim.on_target(me, b.pos, act.yaw, act.pitch, slack)
              or (loose is not None and s.aim.landing(now, loose["early"], tid))) and seen_fire
        if ((head_only and not profiles.own_hands(s.p)) or direct_fire) and (
                w == "dmr" or percentage_sniper(s.p, me) or h4 or demon_precision_snap(s.p, s.game, me)):
            # (Blind: no head snap, its trigger waits on its own aim)
            # The final shot command snaps to the selected part after the turn cap (Halo 4 Demon: every gun it locks,
            # Bot.think h4_lock).
            on = seen_fire
        if not on and seen_now and clear and d < 1.6:
            # point blank: he fills the view. A man circling us at arm's length is hit by shooting while
            # turning, not by waiting for the aim to settle, but on his body: it fired anywhere within
            # 0.6 rad of him (34 degrees) and missed the player standing still
            on = abs(wrap(math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x) - act.yaw)) < math.atan2(0.2, max(d, 0.3))
        if profiles.fixed_noble(s.p) and w in PRECISION:
            # (custom, Nov 20, owner: "never miss a shot from here on out with precision weapons") Noble presses a
            # precision gun only on the tick its lock is on him (Aim.noble_lock: the exact led point sent this tick),
            # never while it swings on; the head snap after the turn cap then moves it by nothing (Bot.think)
            on = on and getattr(s.aim, "noble_on", None) == tid
        if (on or direct_fire and seen_fire) and target is not None and not s.kit.can_shoot(now, me, target, snap):
            on = False                 # into an armor lock, through a dome, at a decoy shot once
            if direct_fire:
                seen_fire = False      # stop an automatic burst when the target becomes protected
        if s.dry(me):                  # nothing to shoot with: punch if close, else go rearm
            on = False
            if d < s.melee_r():
                act.melee = True
        blast = BLAST.get(w)
        mates_near = any(p.team == me.team and p.alive and p.id != me.id and dist(p.pos, b.pos) < (blast or 1.5)
                         for p in snap.players)
        nade_ok = s.nade_clear(me, b.pos, snap)     # (a grenade's own rule: nade_clear, not the gun's blast)
        facing = on
        if blast and (d < blast or mates_near):
            on = False                 # never fire an explosive inside its own blast or onto a teammate
            if d < MELEE_R:            # (guide 01: rockets never within 15 ft of self; melee instead)
                act.melee = True
        # inside the blast with nothing else loaded (choose_weapon switches when it can) and no swing landing:
        # being shot while holding fire is dying for nothing. A trade beats it
        hurt = now - getattr(s, "hit_at", -9.0) < 0.8
        cornered = bool(blast) and d < blast and not mates_near and (hurt or not getattr(s, "can_melee", True))
        s.cornered_since = (getattr(s, "cornered_since", None) or now) if cornered else None
        trade = cornered and facing and now - s.cornered_since > (0.4 if hurt else 1.5)
        if trade:
            on = clear
            s.notes.append("inside the blast, nothing else: trade")
        blocked = bool(blast) and (d < blast or mates_near) and not trade
        if w in LUNGE:
            # the sword lunges, the hammer swings: the moment the reticle is red (red_reticle: in the weapon's autoaim
            # range and cone), then the game's lunge locks on. Not before: a press off the red cone (0.6 rad of the view
            # before, 34 deg) swung at the air and the next swing came too late (issue #3)
            on = seen_now and clear and red_reticle(me, b.pos, w, s.game) and (
                target is None or s.kit.can_shoot(now, me, target, snap))
        if (w in ("shotgun", "scattershot") and d > reach(w)
                and s.p.tactics > 0.15):
            on = False                 # a shotgun past its reach only gives us away: close in first (a Recruit
                                       # fires it anyway: out of band, guide 01 section 9)
        elif on and not trade and d > reach(w) * OUT_OF_REACH and w not in CHARGE and s.p.tactics > 0.15:
            # far past the gun's reach shots waste ammo and give us away. A short burst back at a man shooting us is
            # the deterrent, every few seconds; otherwise close in (fwd above) or switch (choose_weapon)
            if under_fire and now >= getattr(s, "deter_at", 0.0):
                s.deter_at, s.deter_until = now + s.rng.uniform(2.5, 4.0), now + s.rng.uniform(0.2, 0.35)
            if now >= getattr(s, "deter_until", 0.0):
                on = False
                if not s.notes or s.notes[-1] != "out of reach: hold fire":
                    s.notes.append("out of reach: hold fire")
        locks = (w == "rockets" and s.game in LOCK_GAMES) or w == "missile_pod"   # the pod locks wherever it is (H3,
        if locks and target is not None and target.vehicle != -1 and s.p.tactics > 0.15:   # ODST: review F3)
            s.on_since = (getattr(s, "on_since", None) or now) if on else None
            if on and now - s.on_since < 0.9:
                on = False             # hold the reticle on the vehicle until the lock (guide 03), then fire
        else:
            s.on_since = None          # the next vehicle starts its lock again (review F2: a stale time skipped it)
        hold = False
        if getattr(s, "charge_w", None) != w:
            s.charge_since = None      # a charge belongs to the gun that started it (a switch drops it)
        retry_on = on and seen_fire and clear and not blocked
        if s.drop_ready_wait(now, me, act):
            pass                       # (custom, Nov 24: the bomb just dropped, the gun not ready: the press waits)
        elif s.retry_after_grenade(now, me, retry_on, act, d):
            hold = bool(act.fire and w in AUTO)
        elif w in CHARGE:
            how = ("release", 0.05) if trade else CHARGE[w]      # a trade is a tap: one bomb now
            s.charge_fire(now, me, target, tid, d, on, seen_now and clear and not blocked, act, how)
        elif h4 and w in AUTO and d <= H4_HOLD_R:
            act.fire = s.shot_now = bool(on)          # Halo 4 Demon: held while the locked view has him
        elif h4 and w not in AUTO and d <= H4_TAP_R:
            # Halo 4 Demon: a fresh press every other tick while the line holds; the gun fires the moment it can
            act.fire = s.shot_now = bool(on) and not getattr(s, "h4_pressed", False)
        elif w in AUTO and (d < SHORT_BAND or s.p.tactics <= 0.15 or w in BEAM):
            # up close an automatic keeps the trigger down: it stays down through a wobble off him, not just while
            # dead on. A beam at any range
            if on:
                s.spray_until = now + s.rng.uniform(0.25, 0.45)
            hold = seen_fire and now < getattr(s, "spray_until", 0.0)
            act.fire = s.shot_now = hold
        elif w in AUTO:
            # the top of Short band and past it: 3-5 round bursts keep the spread tight (guide 03)
            if on and now >= s.next_fire:
                s.burst_until = now + s.rng.uniform(0.22, 0.4)
                s.next_fire = s.burst_until + s.rng.uniform(0.15, 0.3)
            act.fire = s.shot_now = seen_fire and now < getattr(s, "burst_until", 0.0)
        elif on and now >= s.next_fire:
            act.fire = s.shot_now = True
            s.next_fire = now + s.fire_gap(w, d, target, snap.shieldless)
            if s.rng.random() < s.p.jumpy * JUMP_SHOT * s.p.jump:
                act.jump = True    # jump shot (never for bots with jump skill 0)
        act.zoom = s.zoom_level(now, w, d, seen_now)
        if h4 and seen_fire and w in H4_SNAP:
            s.h4_lock = (tid, head)                    # Bot.think locks the view onto this part
        if direct_fire and target is not None:
            s.dry_part(now, tid, target, head, act.fire, head_clear if not head else chest_clear)
        # he ducked behind cover close by: flush him out with a grenade where he went, once per time out of sight, the
        # aim already on the spot (no flick to throw) (the line to him gone 0.5-3 s, out of sight or seen through the
        # level, 4-16 u; until then 4-14 u, the aim within 0.3 rad)
        blind_for = now - s.per.clear_at.get(tid, -9.0)
        if seen_now and clear:
            s.flush_rolled = False
        elif 0.5 < blind_for < 3.0 and not getattr(s, "flush_rolled", False) and 4.0 < d < 16.0 and s.p.tactics > 0.3:
            s.flush_rolled = True
            ya, _ = angles_to(eye(me), b.pos)
            if (now >= s.grenade_ready_at and nade_ok and abs(wrap(ya - act.yaw)) < 0.45
                    and s.rng.random() < min(1.0, 1.3 * s.p.grenades * (0.4 + 0.6 * s.p.tactics))):
                act.grenade = True
                s.grenade_ready_at = now + s.rng.uniform(3, 7)
                s.notes.append("grenade: flush him out")
        if head and on and not h4 and s.rng.random() < s.p.crouchy * 0.5:
            act.crouch = True      # crouch at the kill (not Halo 4 Demon: the view drops 0.18 u under its locked shot)
        if (not fixed_high and s.grenades_allowed() and now - s.engaged_since < 0.6 and 4 < d < 25 and now >= s.grenade_ready_at and nade_ok
                and getattr(s, "nade_open", False)):   # a Regular "forgets to throw grenades" (guide 01 s9): by tactics
            act.grenade = True     # grenade opener (from 4 u: a frag's blast is under 2 u)
            s.nade_open = False
            s.grenade_ready_at = now + s.rng.uniform(3, 7)
        elif (target is not None and target.vehicle != -1 and s.p.personality == "spammer" and 3 < d < 15
              and now >= s.grenade_ready_at and nade_ok):
            act.grenade = True     # the Grenadier sticks the vehicle up close (vehicle_mission)
            s.grenade_ready_at = now + s.rng.uniform(3, 6)
            s.notes.append("grenade: the vehicle")
        elif (not fixed_high and s.grenades_allowed() and seen_now and 4 < d < 22 and now >= s.grenade_ready_at and nade_ok
              and s.rng.random() < NADE_RATE * dt * s.p.grenades):
            # another one into a fight that goes on (a person throws through a long fight). Easy too since (the
            # player: yes to Easy toward 70%; 0.55-0.63 a minute live, the player 2.37)
            act.grenade = True
            s.grenade_ready_at = now + s.rng.uniform(3, 7)
            s.notes.append("grenade: keep the pressure")
        spot = s.kit.grenade_spot(now, me, target, snap) if target is not None else None
        if spot is not None and 1.5 < d < 20 and now >= s.grenade_ready_at and s.nade_clear(me, spot, snap) and w not in LUNGE:
            # beside an armor lock (the splash lands as it ends), into the heal field he stands in,
            # at a hardlight user's feet (guide 08)
            act.yaw, act.pitch = angles_to(eye(me), spot)
            act.grenade, s.grenade_ready_at = True, now + s.rng.uniform(4, 9)
            s.notes.append("grenade: counter his ability")
            s.att = ["grenade", tid, round(spot.x, 1), round(spot.y, 1)]
        if (b.pos - me.pos).flat() < s.melee_r() and abs(b.pos.z - me.pos.z) < 1.3 and w not in LUNGE:
            act.melee = True
        if w in LUNGE:
            # the sword and the hammer attack with the trigger (the hammer's swing, the sword's lunge); the melee button
            # is only a bash
            act.melee = False
            # and no grenade: one at the man it runs at kept it off its own blast's spot (own_grenade, NADE_CLEAR 4.5 u,
            # 3 s), the "bubble" round him (issue #3; Cyberdyne 20261031-014033: 191 of 909 sword-in-hand fight
            # rows within 4.5 u were "grenade: clear of my own", 171 of them walking away from him)
            act.grenade = False
            if act.fire and w == "sword" and now - getattr(s, "lunge_t", -9.0) > CLASH_MELEE[1]:
                s.lunge_t = now                 # the first press of this exchange
            # a sword clash (both lunged, both parried): the one still standing follows with a quick melee, once. Not
            # Easy
            since = now - getattr(s, "lunge_t", -9.0)
            if (w == "sword" and s.p.tier != "novice" and target is not None and target.alive and target.weapon == "sword"
                    and CLASH_MELEE[0] <= since <= CLASH_MELEE[1] and getattr(s, "clash_for", None) != s.lunge_t
                    and seen_now and (b.pos - me.pos).flat() < MELEE_R + 0.3 and abs(b.pos.z - me.pos.z) < 1.3):
                act.melee, act.fire, s.shot_now, s.clash_for = True, False, False, s.lunge_t
                s.notes.append("sword clash: melee")
        if w in LUNGE and act.fire and s.game in MELEE_TRIGGER:
            # Reach: a "melee only" weapon (its tag's flag) attacks through the melee action, the trigger alone did
            # nothing (live Boardwalk Infection: 1160 trigger presses in reach, no damage; with the melee bit the first
            # press lunged 1.47 u from 2.2 u and killed)
            act.melee = True
        if (act.melee and w not in LUNGE and target is not None and not s.dry(me) and me.shield < target.shield - 0.5
                and s.p.tier == "novice"):
            act.melee = False      # no melee trade on the lower shield (guide 01 Melee): shoot, back off. Easy only since
        # (by the melee's own reach, floor distance: by 3D distance a man 1.5 u off and 1.2 u under left it unset while
        # the melee was on, and a novice's tick failed, tools/test_modes.py)
        near = (b.pos - me.pos).flat() < 1.6 and abs(b.pos.z - me.pos.z) < 1.3
        s.close_since = (getattr(s, "close_since", None) or now) if near else None
        if act.melee and w not in LUNGE and s.p.tier == "novice" and not s.dry(me) and now - s.close_since < 1.5:
            act.melee = False      # Easy is slow to swing: it keeps shooting the man in its face
        if act.melee:
            # one press per swing, the swing plays out before the next (guide 01: two melees kill a full
            # shield). Reach's melee bit is press-only: a held one gave one swing per close fight
            if now < getattr(s, "melee_at", 0.0):
                act.melee = False
            else:
                s.melee_at = now + s.rng.uniform(0.6, 0.9)
        if (w in LUNGE and on) or act.melee:
            # the red reticle's target in the action (shared.h HB_TARGET_SHIFT), as a player's own input carries it: the
            # game's sword / hammer / melee lunge locks on from it; botcore had cleared it, and no bot press lunged
            act.lunge_at = tid
        # the fight's own reasons (tools/observer.py): on target or not, how long unseen, chasing by
        # the nav, held fire for a splash weapon, out of ammo
        s.fx = dict(d=round(d, 1), on=bool(on), hold=bool(hold), unseen=round(min(unseen, 99.0), 1),
                    chase=bool(unseen > 0.5 and s.p.tactics > 0.15), strafe=bool(act.strafe), press=bool(s.pressed_in),
                    splash_hold=bool(blast and (d < blast or mates_near)), dry=bool(s.dry(me)),
                    charge=round(now - s.charge_since, 2) if getattr(s, "charge_since", None) is not None else None,
                    zoom=act.zoom)
        if direct_fire:
            s.fx.update(part="head" if head else "chest", line=clear)

    def relocate_point(s, now, me, snap):
        """After a kill in SWAT (no shields: every shot gives the shooter away) or with a sniper, Normal and up move off
        the spot the shot came from (audit SLAY-SWAT-07, SLAY-SNIPE-03): to cover from where the dead man stood, for 3
        s. The kill: the man it fought died within a second of its last shot."""
        if s.p.tier == "novice" or not (snap.shieldless or me.weapon in SNIPERS) or me.has_flag:
            return None
        held = getattr(s, "relocate_to", None)
        if held is not None and now < getattr(s, "relocate_until", 0.0):
            return held if dist(me.pos, held) > 1.0 else None
        g = s.goal
        e = snap.player(g[1]) if g[0] == "fight" and isinstance(g[1], int) else None
        if e is None or e.alive or now - getattr(s, "last_shot_t", -9.0) > 1.0:
            return None
        spot = s.cover_from(me, [e.pos])
        if spot is None or dist(me.pos, spot) > COVER_NEAR:
            return None
        s.relocate_to, s.relocate_until = spot, now + 3.0
        s.note("a kill: off this spot")
        return spot

    def regroup_point(s, now, me, snap, seen, post):
        """Alone against two (Normal and up): no teammate within FORM_R (8 u, the director's formed-up measure) and two
        enemies on us, in sight or one of them just hit us, hurting us now and not behind us on health: break the line
        of one, to cover that blocks them both, else back toward a teammate within 15 u, shooting on the way (think's
        retreat). (Sim: with no hurt or health test it cost Normal 15% of its kills, 227 -> 193.) Not when all in
        (posture 0.75+, the blitz), not with a man to finish (shield down within 8 u), not with nowhere to go (in the
        open: fight it out). Live deaths (logs/tmp/unseen.py, crit.py): of 153 to a man not seen before his first hit,
        105 came while the bot fought someone else (it turned to him in a median 0.14 s; the crossfire killed it);
        36-45% of deaths had nobody within 8 u and 33-54% two or more enemies on the bot."""
        if s.p.tier == "novice" or me.has_flag or post >= 0.75 or getattr(s, "blitz_until", 0.0) > now:
            return None
        if any(p.team == me.team and p.alive and p.id != me.id and dist(p.pos, me.pos) < REGROUP_MATE
               for p in snap.players):
            return None
        held = getattr(s, "regroup_to", None)
        if held is not None and now < getattr(s, "regroup_until", 0.0) and dist(me.pos, held) > 1.0:
            return held                                       # (on its way: no flip back into the open each decision)
        foes = set(k for k in seen if dist(me.pos, s.per.beliefs[k].pos) < 20.0)
        att = getattr(s.per, "attacker_id", None)
        if att in s.per.beliefs and now - getattr(s.per, "attacker_t", -9.0) < 1.0:
            foes.add(att)
        if len(foes) < 2 or now - getattr(s, "hit_at", -9.0) > 1.0:
            return None                                       # (two about but not hurting us: fight on)
        mine = me.shield + me.health
        if all(snap.player(k) is None or snap.player(k).shield + snap.player(k).health < mine - 0.2 for k in foes):
            return None                                       # ahead of both on health: take them
        for k in foes:
            e = snap.player(k)
            if (k in seen and e is not None and e.shield <= 0.25 and (not snap.shieldless or e.health <= 0.5)
                    and dist(me.pos, e.pos) < 8.0):
                return None                                   # a kill to take first
        spot = s.cover_from(me, [s.per.beliefs[k].pos for k in foes])
        if spot is None or dist(me.pos, spot) > COVER_NEAR * (0.5 + 0.5 * s.p.tactics):
            mates = [p for p in snap.players if p.team == me.team and p.alive and p.id != me.id
                     and dist(p.pos, me.pos) < 15.0]
            spot = min(mates, key=lambda p: dist(p.pos, me.pos)).pos if mates else None
        if spot is None:
            return None
        s.regroup_to, s.regroup_until = spot, now + 2.0
        s.note("alone against two: pull back")
        return spot

    def vehicle_stalled(s, now, me, v, vp):
        """Walking to a vehicle and no closer to its seat for 6 s (short of the door): it cannot be reached from here, so
        give it up 30 s as headway does places. The Pit, live: bots stood still 3 u from the Warthog in blue's garage,
        the nav's next step their own spot, its 'drive' order renewing the goal for minutes (the player's corner, flags
        at 111.8, 252.9 and 259.6 s: #14, #6 and #7 at (-16.8, 14.0), goal vehicle 3799252997)."""
        d = (me.pos - vp).flat()
        w = getattr(s, "veh_way", None)
        if w is None or w[0] != v["handle"] or d < w[1] - 0.5 or now - w[3] > 1.0:   # (a new walk to it: a new clock)
            s.veh_way = (v["handle"], d, now, now)
            return False
        s.veh_way = w[:3] + (now,)
        if now - w[2] < 6.0:
            return False
        s.__dict__.setdefault("veh_ban", {})[v["handle"]] = (now + 30.0, Vec(*v["pos"]))   # (where it stood: veh_banned)
        s.veh_way, s.vehicle_until, s.vehicle_retry_at = None, now, now + 20.0
        return True

    def power_commit(s, now, me, snap, scores, hit_recent):
        """(custom, Nov 18, owner: "commit to them unless an enemy is close", then "if the bot thinks it can win the
        fight from any range it commits to the push" and the recharge first when hurt with an enemy near) On its way to
        a power weapon (its goal an item that power_at says is one, still scored, so still believed there and not given
        up as unreachable), the run goes on (POWER_COMMIT_MARGIN over the best other goal) while:
        - the men who can fight it now (known under POWER_COMMIT_FRESH s old: within POWER_COMMIT_CLOSE whatever the
          walls, with an open line to it within DEMON_WATCH_R, or the man who just shot it) are a fight it wins:
          odds (brain/odds.py, all of them on it at once) of POWER_PUSH_ODDS or better. Losing: the usual choice.
        - its shield is not under POWER_RECHARGE_SHIELD with an enemy known within POWER_RECHARGE_R (then the usual
          choice: the recharge rules' cover); no enemy that near, it goes on and the shield comes back on the way
        - the run is under POWER_COMMIT_MAX s
        A Demon shoots the men in view on its way (on_way_target); every other tier keeps its fights (the run goes over
        the rest only). Not in a vehicle nor carrying. The owner's Forge World 20261118-180057: about 170 runs at the
        rockets ended after 1-4 s for a hunt (78), a retreat (35) or a fight (30), and were begun again from farther off;
        one bot got them, at 206 s, by the east ramp the nav takes."""
        g = s.goal
        run = getattr(s, "power_run", None)
        if (not POWER_COMMIT or g[0] != "item" or not isinstance(g[1], Vec) or g not in scores
                or me.vehicle not in (None, -1) or me.has_flag or not s.power_at(g[1], snap)):
            s.power_run = None
            return
        if run is None or (run[0] - g[1]).flat() > 1.0:
            run = s.power_run = (g[1], now)
        if now - run[1] > POWER_COMMIT_MAX:
            return
        known = {k: b for k, b in s.per.beliefs.items() if isinstance(k, int) and now - b.t < POWER_COMMIT_FRESH
                 and snap.player(k) is not None and snap.player(k).alive and snap.player(k).team != me.team}
        if (not snap.shieldless and odds_model.shield_left(me) < POWER_RECHARGE_SHIELD
                and any(dist(me.pos, b.pos) < POWER_RECHARGE_R for b in known.values())):
            return                                  # hurt with a man near: cover and the shield first
        att = getattr(s.per, "attacker_id", None)
        try:
            T = s.T() if s.map is not None else None
        except Exception:
            T = None

        def can_fight(k, b):
            d = dist(me.pos, b.pos)
            if d < POWER_COMMIT_CLOSE or (hit_recent and k == att):
                return True
            if d > DEMON_WATCH_R or T is None:
                return False
            try:
                return bool(T.los(b.pos, me.pos))
            except Exception:
                return True
        men = [k for k, b in known.items() if can_fight(k, b)]
        if hit_recent and att is not None and att not in men and att in s.per.beliefs:
            men.append(att)                         # (shot by a man it has no fresh belief of: he counts too)
        if men:
            th = [t for k in men for _, t in s.odds_threats(now, me, snap, [], only=k, all_aware=True)]
            o = odds_model.simulate(th) if th else 9.0
            if o < POWER_PUSH_ODDS:
                return                              # it would lose: the usual choice (break off, cover, fight)
        rest = {k: v for k, v in scores.items() if k != g and (profiles.demon_rules(s.p) or k[0] != "fight")}
        top = max(rest.values()) if rest else scores[g]
        if scores[g] < top + POWER_COMMIT_MARGIN:
            scores[g] = top + POWER_COMMIT_MARGIN
            s.note("power weapon run: committed" + (f", wins against {len(men)}" if men else ""))

    def power_spawn(s, q):
        """A power weapon's spawn (a map item: a weapon of value 0.8 or more) at q."""
        return any(it["kind"] == "weapon" and it["value"] >= 0.8 and dist(it["pos"], q) < 0.5
                   for it in s.map.get("items", []))

    def power_at(s, q, snap):
        """(custom, Nov 10) A power weapon at q: its spawn (power_spawn), or one of the map's power guns or Halo 4's
        power drops lying there (director.power_runs' list)."""
        if s.power_spawn(q):
            return True
        power = {it["name"] for it in s.map.get("items", []) if it["kind"] == "weapon" and it["value"] >= 0.8}
        power |= set(s.map.get("ordnance_power", ()))
        return any(n in power and dist(g, q) < 1.0 for n, g in (snap.ground_weapons or ()))

    def slayer_post(s, snap):
        """(custom, Nov 10) Team Slayer, Legendary / Blind / Scaling / Demon (profiles.high_ground) posted (Order "mid"):
        the post it holds (ANCHOR_R), else None."""
        o = s.order
        if snap.mode == "slayer" and o.role == "mid" and o.point is not None and profiles.high_ground(s.p):
            return o.point
        if o.role == "mid" and o.point is not None and profiles.kd_warrior(s.p):
            return o.point          # (custom, Nov 29) a KD Warrior's hot spot, every mode (director.kd_orders)
        return None

    VEH_BAN_MOVED = 4.0    # u: (custom) a vehicle given up on (vehicle_stalled) is no longer banned once moved this far

    def veh_banned(s, v, now):
        """A vehicle this bot found no way to lately (vehicle_stalled), while it still stands where it was found. (custom,
        Nov 12) Once it has moved (a person drove or flew it off) the ban is gone: live Forge World 20261112-200003, a
        Blind bot gave up on a parked Falcon at 576 s, the owner took off in it at 583 s, and the bot ignored the call
        onto its gun 584-604 s, the Falcon set down 11 u away."""
        goose = getattr(s, "goose_radar", None)
        if goose is not None and goose[0] == now and goose[1] and vehicles.kind_of(v["kind"]) == "mongoose":
            return True       # (custom, Nov 25) an enemy on radar: no Mongoose now (goose_off_limits, set in decide)
        use = getattr(s, "goose_use", None)
        if (use is not None and not use[1] and vehicles.kind_of(v["kind"]) == "mongoose"
                and not (s.order.role in ("drive", "ride", "board") and s.order.target == v["handle"])):
            return True       # (custom, Nov 27) not its own pick: no objective trip for it (goose_rules.self_ok, decide);
                              # the director's orders onto one were checked when given (goose_goal, rider_calls)
        park = getattr(s, "parked_ban", {}).get(v["handle"])
        if (park is not None and park[0] > now and dist(Vec(*v["pos"]), park[1]) < s.VEH_BAN_MOVED
                and v.get("riders", 0) <= park[2]):
            return True       # (custom, Nov 15) left parked with nobody driving: not again until a rider joins it
        ban = getattr(s, "veh_ban", {}).get(v["handle"])
        if ban is None:
            return False
        until, at = ban if isinstance(ban, tuple) else (ban, None)
        return until > now and (at is None or dist(Vec(*v["pos"]), at) < s.VEH_BAN_MOVED)

    def keep_off(s, me, target, d):
        """Normal and up, against a man with a sword or a hammer and no such weapon of our own: back off while he is within
        his reach and 1.5 u more (guide 03: "a bot without a sword keeps 25 ft away ... shoots the head during the
        approach"; audit JUG-02, the Juggernaut's hammer). A shotgun holds its ground: it wins at the corner."""
        if s.p.tier == "novice" or target is None or target.weapon not in LUNGE or me.weapon in LUNGE:
            return False
        if me.weapon in ("shotgun", "scattershot"):
            return False
        return d < reach(target.weapon, s.game) + 1.5

    def sword_cover(s, now, me, b, target, d):
        """A sword or hammer is a close-quarters weapon (issue #3: it should not run across an open field at someone far
        away): Normal and up, a man past SWORD_OPEN with a gun who looks at us is waited for in cover from him (the
        nearest within COVER_NEAR), as an ambush; None: run at him (close, he looks away, no cover, a blitz on)."""
        # (only from a gun that reaches us there: Reach Boardwalk Infection, live, a zombie hid 4 minutes 28-33 u from
        # survivors whose shotguns watched it)
        if (s.p.tier == "novice" or d <= SWORD_OPEN or target is None or target.weapon in LUNGE
                or reach(target.weapon, s.game) < d
                or getattr(s, "blitz_until", 0.0) > now or not aims_at(target, me, 0.35)):
            return None
        held = getattr(s, "sword_hide", None)
        if held is not None and now < held[1] and dist(held[0], me.pos) < COVER_NEAR + 2.0:
            return held[0]
        spot = s.cover_from(me, [b.pos])
        if spot is None or dist(spot, me.pos) > COVER_NEAR:
            return None
        s.sword_hide = (spot, now + 2.0)
        s.note("sword: to cover, not across the open")
        return spot

    def push_in(s, me, b, target, snap, d, lo):
        """Close the distance, Normal and up: with a gun better up close (an automatic, a shotgun), or on a man whose
        shield is down within 8 u, on its own floor, until melee reach; a rifle at arm's length steps in to the melee
        rather than backing off. Never a sniper or a launcher (their reach, their blast); the sword and hammer rush
        already. Live, in band the stick closed on 9-12% of fight ticks (The Pit, Spire, Avalanche; logs/tmp/gunuse.py)."""
        w = me.weapon
        if s.p.tier == "novice" or w in SNIPERS or w in BLAST or w in LUNGE or abs(b.pos.z - me.pos.z) > 1.3:
            return False
        if target is not None and target.weapon in LUNGE:
            return False                                  # never into a sword or a hammer (keep_off)
        if d <= s.melee_r() * 0.8:
            return False
        weak = (target is not None and target.alive and target.shield <= 0.25
                and (not snap.shieldless or target.health <= 0.5))
        return w in CQ or (weak and d < 8.0) or d < min(lo, 2.0)

    def press_on(s, me, b, target, snap, d, unseen):
        """Intent to kill (profiles.PRESS, rolled per fight): inside the gun's band a Heroic or Legendary bot walks in on
        the man it fights, strafing on the way, instead of holding its ground: while he is in view, the only man in view
        or shield down, and the trade even or better (his shield down: always), to PRESS_NEAR. A skilled player walked
        toward the man in view 47% of the in-view time, Legendary 33% (tools/intent.py). Not with a sniper, a launcher,
        a sword or a hammer (their own rules), not onto another floor, not into his sword, not in a match without
        shields (Halo 2 SWAT's Legendary already plays as it should)."""
        if not getattr(s, "press_fight", False) or snap.shieldless or target is None or not target.alive:
            return False
        w = me.weapon
        if w in SNIPERS or w in BLAST or w in LUNGE or target.weapon in LUNGE or unseen > 0.25:
            return False
        if d <= PRESS_NEAR or abs(b.pos.z - me.pos.z) > 1.3:
            return False
        if target.shield <= 0.25:
            return True                      # his shield is down: commit to the kill
        even = me.shield + me.health >= target.shield + target.health - 0.3
        if len(s.per.visible_enemies()) > 1:
            # two in view: hold (regroup_point and the retreat rules decide). (Custom, Nov 8) Halo 4 Demon walks in
            # still when its shield is at his or over and the odds, teammates counted, are ODDS_ENGAGE or better
            return (s.team_demon() and even and me.shield >= target.shield + DEMON_PRESS_LEAD
                    and getattr(s, "last_odds", 0.0) >= ODDS_ENGAGE)
        return even

    PART_DRY_SHOTS = 3   # ... and at least this many presses at it (Reach's paced DMR: 2 misses in a row are common)

    def dry_part(s, now, tid, target, head, fired, other_clear):
        """Halo 4 and Reach Demon direct fire: presses at one part of him for PART_DRY_S, PART_DRY_SHOTS of them at least,
        with no hit on him (his shield and body never dropped) while the other part's line is clear: that one for
        PART_FLIP_S (part_flip, fight). A new man, a new part or a hit starts the count again."""
        vit = target.shield + target.health
        st = getattr(s, "part_dry", None)
        if st is None or st["tid"] != tid or st["head"] != head or vit < st["vit"] - 0.005:
            st = s.part_dry = dict(tid=tid, head=head, first=None, n=0, vit=vit, was=False)
        st["vit"] = vit
        if fired and not st["was"]:
            st["n"] += 1
            if st["first"] is None:
                st["first"] = now
        st["was"] = bool(fired)
        dry = st["first"] is not None and now - st["first"] >= PART_DRY_S and st["n"] >= s.PART_DRY_SHOTS
        if dry and target.vehicle not in (None, -1):
            # (a rider: both parts are his head; his vehicle took the rounds where the hull model has none. Held off
            # him PART_FLIP_S: his glassed mark sends us round, or another man is fought)
            s.__dict__.setdefault("rider_dry", {})[tid] = now + PART_FLIP_S
            s.part_dry = None
            s.note("rider dry: hold, go round")
        elif dry and other_clear:
            s.part_flip = (tid, not head, now + PART_FLIP_S)
            s.part_dry = None
            s.note("part dry: the " + ("chest" if head else "head"))

    def fire_gap(s, w, d, target=None, shieldless=False):
        """Seconds to the next press of a one-shot-a-press weapon: spam up close, the paced cadence at Medium,
        a little slower at Long (guide 03: DMR "At Short band spam; at Medium pace at 0.4 s; at Long 0.5
        s"). A Recruit keeps one pace at every range."""
        paced = FIRE_GAP.get(w, 0.2)
        if w == "sword":
            return LUNGE_GAP * s.rng.uniform(0.9, 1.2)    # pressed again and again in reach, as the player does
        if s.p.tactics <= 0.15:
            return paced * s.rng.uniform(1.0, 1.5)
        if profiles.fixed_noble(s.p) and w == "dmr" and d <= NOBLE_FAST_R:
            # (custom, Nov 22, the owner: "I want the Noble difficulty to shoot at that pace from within 7u. And my last
            # few shots I kind of showed how to shoot 4 as fast as possible and pace the last one for a headshot") his
            # recording (logs/dmr_pace_20261122-194712): 38 of 54 back-to-back gaps 360-379 ms, the fastest 364 ms (the
            # DMR's own limit, 22 ticks), and each string four at that, the fifth 483-650 ms later (median 0.55 s), the
            # head shot once the shield is down. His shield up: NOBLE_DMR_FAST; down (the kill shot): NOBLE_KILL_PACE
            down = target is not None and (target.health <= 0.5 if shieldless else target.shield <= 0.05)
            return NOBLE_KILL_PACE if down else NOBLE_DMR_FAST
        if profiles.fixed_noble(s.p) and w in PRECISION:
            # (custom, Nov 20, owner: "never miss a shot ... with precision weapons") Noble: the paced cadence at every
            # range, its reticle's bloom settled for each shot (no Short band spam), a little slower at Long (its tune's
            # long_pace); the pace that lands the most rounds a second as its own shots have taught it (noble.gap)
            return noble.gap(getattr(s, "game", None), w, d, paced, s.rng)
        if d < SHORT_BAND:
            return min(paced, FIRE_FAST.get(w, paced)) * s.rng.uniform(1.0, 1.2)
        return paced * (s.rng.uniform(1.1, 1.35) if d > 10.0 else s.rng.uniform(0.95, 1.2))

    def charge_fire(s, now, me, target, tid, d, on, seen, act, how):
        """Weapons fired by a held charge. Release kind: hold until charged and on him, let go to fire: the
        plasma pistol's overcharged bolt strips a full shield and the precision weapon comes out for the head
        shot (the noob combo, choose_weapon), the plasma launcher's bombs home on what the reticle held, the
        railgun's slug. Auto kind (spartan laser): held on him until it goes off by itself; losing him lets go
        (no wasted shot)."""
        kind, need = how
        w = me.weapon
        since = getattr(s, "charge_since", None)
        if w == "plasma_pistol" and (target is None or target.shield <= 0.25 or s.p.tactics <= 0.15):
            s.charge_since = None      # no shield to strip (or a Recruit, who never learned it): plain shots
            if on and now >= s.next_fire:
                act.fire = s.shot_now = True
                s.next_fire = now + s.fire_gap(w, d)
            return
        if w == "plasma_launcher" and need > 0.05 and target is not None and target.vehicle != -1:
            # on a vehicle: every bomb locked (PL_LOCK_S of the reticle on it) before letting go. The reticle is on it
            # anywhere within the vehicle's size (PL_LOCK_R), not the man-sized window "on" uses: live (Breakpoint
            # 20261103-181702, bot 5) the aim sat within 2.4 deg of a Banshee at 24-37 u for 12 s and never let go.
            # Off it over PL_SLIP s, the clock restarts
            ya, pa = angles_to(eye(me), target.pos)
            r = math.atan2(PL_LOCK_R, max(d, 0.3))
            if seen and abs(wrap(ya - act.yaw)) < r and abs(pa - act.pitch) < r:
                s.pl_on, s.pl_seen = getattr(s, "pl_on", None) or now, now
            elif now - getattr(s, "pl_seen", -9.0) > PL_SLIP:
                s.pl_on = None
            need, on = PL_LOCK_S, s.pl_on is not None and now - s.pl_on >= PL_LOCK_S and now - s.pl_seen < 0.05
        hi = WEAPON_RANGE.get(w, (5.0, 25.0))[1]
        if since is None:
            if seen and d <= hi * 1.3 and now >= s.next_fire:
                s.charge_since, s.charge_w = now, w   # charging while still closing in
                act.fire = True
            return
        held = now - since
        lost = now - s.per.last_seen.get(tid, -9.0)
        if kind == "auto":
            if lost > 0.6 or now - s.per.clear_at.get(tid, -9.0) > 0.3 or held > need + 0.4:   # (no line: let go)
                s.charge_since, s.next_fire = None, now + 0.4    # gone (let go: no shot), or it has fired
                s.shot_now = held > need
                return
            act.fire = True
            return
        if held < need or not on:
            act.fire = True            # charging, or charged and waiting for him to be in the reticle (a fight
            return                     # that ends lets go wherever it looks: think's non-fight branch)
        s.charge_since, s.next_fire = None, now + 0.35           # let go: it fires
        s.shot_now = True
        if w == "plasma_pistol":
            s.combo_at = now

    def zoom_level(s, now, w, d, seen):
        """Scope level for this shot (guide 03): rifles zoom past Short band, snipers past 6 units and to the second
        level past 20; never right after a hit (CE-Reach knock the scope off: re-zoom once the hits stop). Easy zooms
        only with a sniper-type weapon."""
        # (back in the scope 0.5 s after the last hit, Normal and up, not 1 s: of the ticks a scoped gun fought a man in
        # view past its zoom range unzoomed, waiting out a hit was 90% (The Pit) and 95% (Spire), logs/tmp/zoomwhy.py.
        # Halo 4 has no descope on a hit, only flinch: no wait there)
        wait = 0.0 if s.game == "h4" else 1.0 if s.p.tier == "novice" else 0.5
        if w not in SCOPED or not seen or now - getattr(s, "hit_at", -9.0) < wait or (s.p.tier == "novice" and w not in SNIPERS):
            return 0
        if d < ZOOM_FROM.get(w, SHORT_BAND + 0.5):
            return 0
        return 2 if w in SNIPERS and d > ZOOM_FAR else 1

    # shots on target with no damage, over at least DRY_SECONDS, before a bot decides the sight
    # line is blocked. The old 4..16 shots fired within one burst: a shield hit the reader missed
    # or a late damage read taught bots that open lines were walls, so they ignored players
    # standing in front of them (1064 learned blocks on H2A Zenith)
    DRY_SHOTS = {"novice": 40, "average": 24, "strong": 16, "top": 12, "demon": 12}
    DRY_SECONDS = 3.0
    DRY_MIN_RANGE = 8.0            # closer than this the level data's sight line is trusted

    def dry_fire_check(s, me, target, tid):
        """Learn sight lines the level data gets wrong: count shots fired while on target since
        the target last took damage; past the tier's limit the line is marked blocked (shared by
        every bot through the terrain, saved per map), so the bot stops fighting through rock and
        moves to get a real line."""
        if target is None or not target.alive:
            return
        hp = target.shield + target.health
        st = s.__dict__.setdefault("dry_shots", {}).get(tid)
        if st is None or hp < st[1] - 0.005:
            s.dry_shots[tid] = st = [0, hp, None]    # first look, or it just took damage
        st[1] = hp
        if (s.fired_last and not getattr(s, "sniper_missed_last", False)
                and s.aim.on_target(me, target.pos) and dist(me.pos, target.pos) > s.DRY_MIN_RANGE):
            st[0] += 1
            st[2] = st[2] if st[2] is not None else s.now
        if st[0] >= (s.p.extra or {}).get("dry_shots", s.DRY_SHOTS.get(s.p.tier, 24)) and s.now - st[2] >= s.DRY_SECONDS:
            if getattr(s, "_terrain", None) is None:
                from .maps import terrain
                s._terrain = terrain(s.map)
            s._terrain.learn_blocked(me.pos, target.pos)
            s.dry_shots[tid] = [0, hp, None]

    def alt_post(s, now, banned, bans):
        """A walkable open spot within 8 u of the order's point, 3+ u from the banned one and not banned itself, kept 30 s
        (choose_goal: a post headway gave up on is swapped for one beside it). None: none found."""
        cur = getattr(s, "alt_at", None)
        if (cur and now < cur[1] and dist(cur[0], banned) >= 3.0 and dist(cur[0], s.order.point) < 9.0
                and bans.get(s._goal_key(("objective", cur[0])), 0) <= now):
            return cur[0]
        T = s.T()
        for _ in range(3):
            p = T.open_spot(s.order.point, 8.0, s.rng)
            if p is not None and dist(p, banned) >= 3.0 and bans.get(s._goal_key(("objective", p)), 0) <= now:
                s.alt_at = (p, now + 30.0)
                return p
        return None

    @staticmethod
    def _goal_key(goal):
        return goal[0], round(goal[1].x), round(goal[1].y)

    def easy_mover(s):
        """(custom, Nov 13, the owner: Easy "roam a lot more actively without stopping") fixed Easy, not Scaling: the
        bot the keep-moving rules are for (EASY_FIGHT_MOVING, EASY_HUNT_DONE, EASY_LOITER_R, EASY_HEADWAY_S,
        EASY_ROAM_NEAR)."""
        return s.p.tier == "novice" and s.p.extra is None

    def headway(s, now, me, goal, snap=None):
        """A human who has not got any closer to where he is going for 6 s (an item behind a teleporter frame, a
        post the level data puts in a gap he cannot fit) gives up on it for 30 s and does something else. Never a
        carrier's run: with it banned he roamed with the flag (Halo 3 Multi Flag: both carriers dropped their run
        within 6 s and wandered; six pickups, no capture). Never a zone it is to stand in (an Invasion territory, a
        Territories zone, a hill): the fight on the way stalls the walk, and the post swapped for one 3-9 u beside it
        (alt_post) kept attackers off the territory (live Spire 20261105-005649, phase 2: 2,100 of the attackers'
        decisions on such spots against 2,300 on the territory, 5 s inside it in 240 s, the phase lost)."""
        if me.has_flag:
            return
        if goal[0] == "objective" and snap is not None and (
                s.zone_at(snap, goal[1]) is not None
                or (snap.mode == "king" and snap.hill is not None and dist(goal[1], snap.hill) < (snap.hill_r or 2.5) + 0.5)):
            return
        grab = getattr(s, "grab_point", None)
        if grab is not None and goal[0] == "objective" and dist(goal[1], grab) < 1.0:
            return                     # an objective to pick up: keep at it (Spire, live: banned 2 u from the core,
                                       # the attackers roamed; banned in the lift queue 35 u under it, they hunted and
                                       # fetched guns for 30 s at a time)
        key, d = s._goal_key(goal), dist(me.pos, goal[1])
        # progress along the path, not the straight line: a ramp that winds away from the post first (Boneyard's
        # Invasion territories, 5.5 u up) read as 6 s of no progress, and every attacker gave up halfway up (sim)
        T = getattr(s, "_terrain", None)
        if T is None:
            from .maps import terrain
            T = s._terrain = terrain(s.map)
        try:
            # (custom, Nov 23) the field move_to's nav walks (its jump / human ways: Terrain.nav), not one of its own
            # on the walking graph: that was a second full route search per goal, 18.8% of the brain's slow passes in
            # an 8v8 Forge World CTF (logs/brain_profile_reach_forge_halo_20261123-184158.txt)
            human = bool(getattr(T, "hjumps", None) or getattr(T, "hroutes", None))
            c = float(T.field_from(me.pos, goal[1], s.nav_jumps(), human)[T._node(me.pos)])
            if math.isfinite(c):
                d = c
        except Exception:
            pass
        gap, s.way_seen = now - getattr(s, "way_seen", now), now
        if getattr(s, "way_key", None) != key or d < s.way_best - 0.5 or gap > 1.0:
            # (upstream 0.3.0, build 20261118-2355) gap: no headway call for over a second (dead or riding), the clock
            # starts again. A bot that reached a gun, died and respawned going for it again was banned from it at once
            # on the old clock (his sim, Lockout)
            s.way_key, s.way_best, s.way_t = key, d, now
        elif now - s.way_t > (EASY_HEADWAY_S if s.easy_mover() else 6.0) and d > (1.5 if goal[0] == "item" else 4.0):
            # (posts: loitering is near. custom, Nov 13: Easy gives a goal up sooner, EASY_HEADWAY_S)
            if s.runner_objective(goal):
                # (custom, Nov 23) a runner never gives up the objective it is sent for: its way there round the spot it
                # stalled at (reroute_hazards), the next way that reaches it
                s.reroute(now, me, goal)
                s.way_key = None
                return
            s.__dict__.setdefault("goal_ban", {})[key] = now + 30.0
            s.way_key, s.next_decide = None, now

    def runner_objective(s, goal):
        """(custom, Nov 23) Is goal the objective a runner is sent for (its order's point, a way point on it, the live
        point)? Never banned (headway, the bans in decide): it reroutes instead (reroute)."""
        return goal[0] == "objective" and getattr(s.order, "role", None) == "runner" and s.order.point is not None

    def reroute(s, now, me, goal):
        """(custom, Nov 23, the owner: "They need to have the ability to reroute. If the route they take fails they go
        the next route that makes it reachable. I think they shouldnt ban runners anymore") A runner's way to its
        objective stalled (headway): the spot it stalled at, REROUTE_R round its next waypoint, is a hazard to its route
        (Terrain.nav: a wall while any other way exists, the way through it when there is none) for REROUTE_S s, the
        last REROUTE_MAX of them, kept while the objective is the same. Live Renegade CTF 20261123-223329, 345-385 s:
        three runners 2-8 u from their flag, still on its stand, waited for a defender to look away and for their
        shields; 6 s with no progress banned the flag for 30 s and they took guns lying under the stand instead."""
        aim = getattr(s, "wp", None)
        if aim is None or (aim - me.pos).flat() < REROUTE_R + 0.5:
            to = goal[1] - me.pos
            n = to.flat()
            aim = me.pos + to * ((REROUTE_R + 1.0) / n) if n > 0.5 else None
        if aim is None:
            return False
        okey = s._goal_key(("objective", s.order.point))
        spots = [h for h in getattr(s, "reroute_spots", []) if h[5] == okey and h[4] > now][-(REROUTE_MAX - 1):]
        spots.append((round(aim.x, 1), round(aim.y, 1), round(aim.z, 1), REROUTE_R, now + REROUTE_S, okey))
        s.reroute_spots = spots
        s.note(f"route failed: another way in ({len(spots)} spot{'s' if len(spots) > 1 else ''} gone round)")
        return True

    def reroute_hazards(s, now):
        """The spots a runner's route goes round now (reroute): ((x, y, z, r), ...), while its objective is the same."""
        spots = getattr(s, "reroute_spots", None)
        if not spots or getattr(s.order, "role", None) != "runner" or s.order.point is None:
            return ()
        okey = s._goal_key(("objective", s.order.point))
        live = [h for h in spots if h[4] > now and h[5] == okey]
        s.reroute_spots = live
        return tuple(h[:4] for h in live)

    def detour(s, now, me, kind, point):
        """Not every long trip by the shortest way: once per goal, a trip over 15 units goes by a zone off the straight
        line, 25-75 degrees aside, with a chance by the bot's route craft (Easy runs straight: routes 0) and style
        (flankers most). Reached: on to the goal."""
        if kind not in ("objective", "hunt") or s.p.routes <= 0:
            return point
        if getattr(me, "has_flag", False):
            # (custom, Nov 28) a flag carrier goes home by its home lane (director: pick_route, home=True), no side zone
            # on top. The owner's Tempest report 20261128-174410, "Bot had their fglag in our base, decided to run it
            # back to middle": the carrier took Mid as its side zone, rode our Warthog past it to our base and walked
            # back to it from 21 u off home, and died there
            s.detour_pt = None
            return point
        key = (kind, round(point.x), round(point.y))
        if getattr(s, "detour_key", None) != key:
            s.detour_key, s.detour_pt = key, None
            far = (point - me.pos).flat()
            want = (0.3 + 0.5 * s.p.routes) * (1.5 if s.p.personality == "flanker" else 1.0)
            if s.p.personality == "rusher":
                want = 1.0                # (custom, Nov 24, the owner: Rushers "use sneak paths or flanks": every trip)
            if far > 15.0 and s.rng.random() < want:
                line = math.atan2(point.y - me.pos.y, point.x - me.pos.x)
                cands = []
                for z in s.map["zones"].zones:
                    c = z.center
                    dz = (c - me.pos).flat()
                    off = abs(wrap(math.atan2(c.y - me.pos.y, c.x - me.pos.x) - line))
                    if 6.0 < dz < far and (c - point).flat() < far and math.radians(25) < off < math.radians(75):
                        cands.append(c)
                if cands:
                    s.detour_pt = s.rng.choice(cands)
        if s.detour_pt is not None:
            # reached, or passed: nearer the goal than the zone is (a ride, a chase took it there another way; the via
            # points' rule, objective_point). A ride skips this code, so the zone is still set when the bot gets out
            if (me.pos - s.detour_pt).flat() < 3.0 or (me.pos - point).flat() < (s.detour_pt - point).flat():
                s.detour_pt = None
            else:
                s.way_key = None          # (headway: the goal's clock waits while we go round)
                return s.detour_pt
        return point

    def loiter(s, now, me, post, far=2.5, brisk=False):
        """At a post a human is not a statue: he drifts a few steps around it, stops, peeks, and
        drifts again (campers stay longer at each spot). Only spots with floor under them, at most `far` off. (custom,
        Nov 13) brisk (Easy, EASY_LOITER_R): no stops, the next spot as soon as it is at this one, or after 3 s."""
        if (me.pos - post).flat() > max(3.5, far + 1.0):
            s.loiter_pt = None
            return post
        reached = brisk and getattr(s, "loiter_pt", None) is not None and (me.pos - s.loiter_pt).flat() < 0.6
        if getattr(s, "loiter_pt", None) is None or now > s.loiter_until or reached:
            # (shorter stops than 1.5-4 s: bots stood still 16-28% of the time to the player's 13%, half of it at posts,
            # Cyberdyne; 0.6-2 s left Invasion bots still 2-10% of the time, Spire; campers twice as long. 0.8-2.6 s
            # until at a post with room: the Oddball side holding the ball stood 27-59% of its time at its guard posts,
            # the Normals 0.35 on average, Boardwalk; Stockpile and King posts 0.22-0.28; the player 0.13. A small zone
            # keeps the longer stops: quicker ones walked Easy 1.5 u out of a 0.9 u zone)
            room = far >= 1.5
            camp = (1.5 if room else 2.0) if s.p.camping > 0.5 else 1.0
            s.loiter_pt, s.loiter_until = post, now + s.rng.uniform(*((0.4, 1.4) if room else (0.8, 2.6))) * camp
            if brisk:
                s.loiter_until = now + 3.0       # (walking to it; reached, the next at once: above)
            if getattr(s, "_terrain", None) is None:
                from .maps import terrain
                s._terrain = terrain(s.map)
            # several tries, nearer each time: one try (taken 70% of the time) failed on narrow ledges and the bot
            # stood on its post for 10 s and more, only turning its head (Construct, live)
            for r in (far, far * 0.7, far * 0.45, min(1.2, far)):
                a = s.rng.uniform(0, 2 * math.pi)
                q = post + Vec(math.cos(a) * r, math.sin(a) * r, 0)
                if s._terrain.ground_ok(q.x, q.y, post.z, drop=0.6) and s._terrain.los(post, q):
                    s.loiter_pt = q
                    break
        return s.loiter_pt

    def zone_shuffle(s, now, me, centre, act):
        """Holding a zone smaller than a walk's stopping distance (Boneyard's boxes, 0.9 u from the middle): a person
        shuffles side to side across his view in it, never a statue, pulled back toward the middle (live Boneyard: Easy
        stood still 46% of the time to the player's 13%; the loiter's 0.5 u spots ended inside the walk's arrival
        distance). Exempt from the slow-down for walking off the view (the steps are meant to be sideways)."""
        if now >= getattr(s, "shuffle_flip", 0.0):
            s.shuffle_dir = -getattr(s, "shuffle_dir", 1.0)
            s.shuffle_flip = now + s.rng.uniform(0.2, 0.45)
        c, n = math.cos(me.yaw), math.sin(me.yaw)
        vx, vy = -n * 0.4 * s.shuffle_dir + (centre.x - me.pos.x) * 2.0, c * 0.4 * s.shuffle_dir + (centre.y - me.pos.y) * 2.0
        act.forward = max(-1.0, min(1.0, vx * c + vy * n))
        act.strafe = max(-1.0, min(1.0, -vx * n + vy * c))
        s.exact_until = max(getattr(s, "exact_until", 0.0), now + 0.05)
        s.shuffle_until = now + 0.1                # (unstuck: in place on purpose)

    def jump_onto(s, me, target):
        """The landing of a people's jump (LiDAR, Terrain.hjumps) on a raised stand within 3 u of target, at least
        0.4 u over us, that the nav reaches from here (with jumps): the nearest; None without one."""
        T = s.T()
        best, near, ok = None, 0, 0
        for f, t, k, w in getattr(T, "hjumps", ()):
            q = Vec(*k["land"][:3])
            if (q - target).flat() < 3.0 and q.z > me.pos.z + 0.4:
                near += 1
                if T.reaches(me.pos, q, jump=s.nav_jumps(), human=True):
                    ok += 1
                    if best is None or dist(me.pos, q) < dist(me.pos, best):
                        best = q
        s.onto_why = f"{near} landings by it, {ok} reached, {len(getattr(T, 'hjumps', ()))} jumps"   # (the trace's notes)
        return best

    def post_loiter(s, now, me, post):
        """A CTF defender works its post from cover: it moves between the LiDAR cover spots within 4 u of the post that
        see our flag stand (the post among them), a few seconds at each, peeking. loiter()'s random steps up to 2.5 u
        walked defenders out from behind the wall their post is in front of. No such spots: loiter() 1 u."""
        if (me.pos - post).flat() > 6.0:
            s.loiter_pt = None
            return post
        if getattr(s, "loiter_pt", None) is None or now > s.loiter_until:
            key = (round(post.x, 1), round(post.y, 1))
            cache = s.__dict__.setdefault("_post_spots", {})
            if key not in cache:
                if getattr(s, "_terrain", None) is None:
                    from .maps import terrain
                    s._terrain = terrain(s.map)
                T, home, eye = s._terrain, s.map["flags"].get(s.team % 2, post), Vec(0, 0, 0.6)
                cs = getattr(T, "cover_spots", None)
                spots = [post]
                if cs is not None and len(cs):
                    import numpy as np
                    near = np.nonzero((np.hypot(cs[:, 0] - post.x, cs[:, 1] - post.y) <= 4.0)
                                      & (np.abs(cs[:, 2] - post.z) < 1.5))[0]
                    for k in near[:40]:
                        q = Vec(float(cs[k][0]), float(cs[k][1]), float(cs[k][2]))
                        if T.los(q + eye, home + eye) and all(dist(q, o) >= 1.2 for o in spots):
                            spots.append(q)
                cache[key] = spots
            spots = cache[key]
            if len(spots) == 1:
                return s.loiter(now, me, post, 1.0)
            s.loiter_pt = s.rng.choice(spots)
            s.loiter_until = now + s.rng.uniform(2.0, 5.0) * (1.5 if s.p.camping > 0.5 else 1.0)
        return s.loiter_pt

    def aim_head(s, now, me, target, tid):
        """Head or chest, decided once per target, weapon and shield state (a human does not flip
        every tick), precision weapons only (HEAD_AIM): Easy goes for the head 20% of the time
        whatever his shield; the rest aim center of mass until his shield pops (SWAT: from the
        first shot), then the head as often as the tier knows to. Automatic weapons: chest."""
        if target is None or me.weapon not in PRECISION:
            return False
        if profiles.fixed_noble(s.p) and target.vehicle in (None, -1):
            return True                       # (custom, Nov 20) Noble: a precision gun at a man on foot, his head always
        bare = target.shield <= 0.0
        key = (tid, me.weapon, bare)
        if getattr(s, "head_key", None) != key:
            p = (s.p.extra or {}).get("head_aim", HEAD_AIM.get(s.p.tier, 0.5))
            s.head_key, s.head_on = key, s.rng.random() < (p if bare or s.p.tier == "novice" else 0.0)
        return s.head_on

    # --- movement helpers
    def give_way(s, me, snap, act):
        """Walk around a player standing in the way instead of into him (half of all stalls were
        bots pushing into each other at posts and doorways): bend the move up to ~70 degrees
        away from the nearest one ahead within 1.3 units; where the bend has no floor (a
        corridor) slow down and queue behind him instead."""
        mag = math.hypot(act.forward, act.strafe)
        if mag < 0.3:
            return
        move = act.yaw + math.atan2(act.strafe, act.forward)
        best = None
        for p in snap.players:
            # teammates only: an enemy in the way is the fight (bent round every man within 1.3 u, a sword or melee
            # rush turned off the man it ran at, 23-90 deg: a bubble round the target, issue #3)
            if p.id == me.id or not p.alive or p.vehicle != -1 or abs(p.pos.z - me.pos.z) > 0.8 or p.team != me.team:
                continue
            d = (p.pos - me.pos).flat()
            rel = wrap(math.atan2(p.pos.y - me.pos.y, p.pos.x - me.pos.x) - move)
            if d < 1.3 and abs(rel) < 1.0 and (best is None or d < best[0]):
                best = (d, rel, p.vel.flat() > 0.5)
        if best:
            bent = move - math.copysign(1.2 * (1.3 - best[0]) / 1.3 + 0.4, best[1])
            if getattr(s, "_terrain", None) is None:
                from .maps import terrain
                s._terrain = terrain(s.map)
            side = s.feet(me) + Vec(math.cos(bent), math.sin(bent), 0) * 0.6
            l, j, i = s._terrain._node(side)
            if not (s._terrain.lwalk[l, j, i] and abs(s._terrain.lz[l, j, i] - side.z) < 0.6):
                if not best[2]:
                    return   # he stands still: queuing never ends (live, Boneyard: four attackers stood
                             # behind each other at a crate for minutes); walk on, he gets nudged
                # no room to pass (a corridor): queue behind him, the way people do in a doorway
                f = 0.0 if best[0] < 0.9 else 0.4
                act.forward, act.strafe = act.forward * f, act.strafe * f
                return
            act.forward, act.strafe = mag * math.cos(bent - act.yaw), mag * math.sin(bent - act.yaw)

    def note(s, text):
        """Something overrode the plan this tick: the observer shows it (tools/observer.py)."""
        n = getattr(s, "notes", None)
        if n is not None and text not in n:
            n.append(text)

    LEARN_IN_FIGHT = False          # stuck pushes during a fight teach spots (A/B: tools/sim_variant.py)

    REDIRECT_D = 0.55                   # a wall closer than this along the way we walk: step around it
    OBJ_REACH = 3.0                     # u: an objective this near with a clear line is walked at straight (redirect;
                                        # upstream 0.3.0, build 20261114-0323)
    RUNUP_GIVE_UP = 5.0                 # s: a person's run-up not reached by then, the take-off within 2.5 u: from there

    def redirect(s, now, me, act):
        """The 'crosshair distance' (Terrain.clearance) along the way this bot walks: a wall right ahead turns the
        step toward the side with room (the nearest of +-30, +-60 degrees with clearance), before the bot runs into it.
        Not in a fight (strafing there is the fight's own) nor on a route people walked (they know it)."""
        if s.goal[0] == "fight" or getattr(s, "route", None) or me.vehicle != -1:
            return
        T = getattr(s, "_terrain", None)
        if T is None:
            from .maps import terrain
            T = s._terrain = terrain(s.map)
        walk = act.yaw + math.atan2(act.strafe, act.forward)        # (strafe +1 = left)
        # (custom, Nov 28) follow=True here and below: up a ramp the chest ray rides the ramp, not the foot's height
        # (Highlands: the ramps read as a wall 0.25 u ahead, bots stepped onto their sides; Terrain.clearance)
        ahead = T.clearance(s.feet(me), walk, 1.5, follow=True)
        if ahead >= s.REDIRECT_D:
            return
        # (upstream 0.3.0, build 20261114-0323) the objective or gun within OBJ_REACH and nothing between: straight onto
        # it, not turned off by the wall behind it (his live Battle Creek CTF, Nov 14: red's runners came within 4 u of
        # blue's flag 10 times and took it once, "wall ahead: stepping around" 1.3-2.6 u from the flag, the stand being
        # against the base's wall)
        g = s.goal[1] if s.goal[0] in ("objective", "item") else None
        if isinstance(g, Vec) and abs(g.z - me.pos.z) < 1.0:
            dg = math.hypot(g.x - me.pos.x, g.y - me.pos.y)
            to_g = math.atan2(g.y - me.pos.y, g.x - me.pos.x)
            if 0.2 < dg < s.OBJ_REACH and T.clearance(s.feet(me), to_g, 1.5, follow=True) >= min(dg, 1.5) - 0.1:
                rel = to_g - act.yaw
                act.forward, act.strafe = math.cos(rel), math.sin(rel)
                s.note("objective in reach: straight at it")
                return
        att = getattr(s, "att", None)                               # the nav's next point is short of the wall: a
        if att and att[0] == "path" and math.hypot(att[2] - me.pos.x, att[3] - me.pos.y) < ahead + 0.2:
            return                                                  # corner it turns at, not a wall in the way
        # (custom, Nov 26) the same with its eyes elsewhere (watching a man, a radar dot): the step is the nav's own
        # (nav_cmd) and the nav's next point (s.wp) is short of the wall. The owner's Boneyard report 20261126-200759,
        # "they dont use the stairs properly": the way onto the sniper's stairs passes a block's corner 0.25 u off, and
        # bots watching the enemy were stepped aside there; 9 of 318 tries at the stairs' foot went up
        wp = getattr(s, "wp", None)
        if (wp is not None and getattr(s, "nav_cmd", None) == (act.forward, act.strafe)
                and math.hypot(wp.x - me.pos.x, wp.y - me.pos.y) < ahead + 0.2):
            return
        for off in (0.52, -0.52, 1.05, -1.05):
            if T.clearance(s.feet(me), walk + off, 1.5, follow=True) >= 1.2:
                rel = walk + off - act.yaw
                act.forward, act.strafe = math.cos(rel), math.sin(rel)
                s.note("wall ahead: stepping around")
                return

    def blocked_way(s, T, me, snap, yaw):
        """What stops a step along yaw: "wall" (a wall or placed object nearer than REDIRECT_D, Terrain.clearance),
        "vehicle" (one within 1.5 u ahead and 0.9 u to the side: the level data has none), else None. (upstream 0.3.0,
        build 20261112-1632) Not a Halo 3 Elephant: its middle is beside its own bay and deck, where the flags are (way_in
        and round_hull walk its hull). His live Sandtrap 20261112-135123: a bot on the deck 1 u from the capture was
        turned "round" the Elephant it stood on, off the deck, three times in 26 s."""
        if T.clearance(s.feet(me), yaw, 1.0, follow=True) < s.REDIRECT_D:    # (custom, Nov 28: up ramps, redirect)
            return "wall"
        c, sn = math.cos(yaw), math.sin(yaw)
        for v in getattr(snap, "vehicles", ()) or ():
            if s.game in ELEPHANT_GAMES and vehicles.kind_of(v.get("kind", "")) == "elephant":
                continue
            q = vpos(v)
            dx, dy = q.x - me.pos.x, q.y - me.pos.y
            if 0.0 < dx * c + dy * sn < 1.5 and abs(dy * c - dx * sn) < 0.9 and abs(q.z - me.pos.z) < 1.5:
                return "vehicle"
        return None

    def own_grenade(s, now, me, act):
        """Its own grenade: the spot it threw at (the aim's point, s.att) it does not step into for NADE_FUSE s; a step
        toward it within NADE_CLEAR u is turned the other way."""
        if act.grenade and s.att and len(s.att) >= 4 and s.att[2] is not None:
            p = Vec(s.att[2], s.att[3], me.pos.z)
            if 1.0 < (p - me.pos).flat() < 25.0:
                s.nade_at = (p, now + NADE_FUSE)
        n = getattr(s, "nade_at", None)
        if n is None or now > n[1]:
            return
        to = n[0] - me.pos
        d = to.flat()
        if d > NADE_CLEAR or d < 1e-6:
            return
        c, sn = math.cos(act.yaw), math.sin(act.yaw)
        mx, my = c * act.forward - sn * act.strafe, sn * act.forward + c * act.strafe   # strafe + = left
        ux, uy = to.x / d, to.y / d
        toward = mx * ux + my * uy
        if toward <= 0.0:
            return
        mx, my = mx - 2.0 * toward * ux, my - 2.0 * toward * uy       # the step toward it, mirrored away
        act.forward, act.strafe = c * mx + sn * my, -sn * mx + c * my
        s.note("grenade: clear of my own")

    def nade_danger(s, now, me, snap):
        """(custom, Nov 18) The nearest live grenade it has noticed whose blast would reach it: (the point it runs from,
        its kind), or None. Noticed: shown NADE_REACT_MIN s, and the tier's reaction plus NADE_NOTICE * (1 - aware);
        Easy never. A grenade still moving counts where it will be in NADE_DODGE_LOOK s as well. Its own throws (first
        seen at its hand) are left to own_grenade."""
        nades = getattr(snap, "grenades", None)
        if not nades or s.p.tier == "novice" or me.vehicle not in (None, -1):
            return None
        mine = s.__dict__.setdefault("own_nades", set())
        wait = max(NADE_REACT_MIN, s.p.reaction + NADE_NOTICE * (1.0 - s.p.aware))
        best = None
        for g in nades:
            h, since, at = g.get("h"), g.get("since", g.get("t", now)), g.get("pos")
            if at is None or h in mine:
                continue
            first = g.get("from")
            if first is not None and now - since < NADE_OWN_S and (first - me.pos).flat() < NADE_OWN_R:
                mine.add(h)
                continue
            if now - since < wait:
                continue
            pts = [at]
            v = g.get("vel")
            if v is not None and v.flat() > 1.0:
                pts.append(Vec(at.x + v.x * NADE_DODGE_LOOK, at.y + v.y * NADE_DODGE_LOOK, at.z))
            for p in pts:
                d = (p - me.pos).flat()
                if d < NADE_DODGE_R and abs(p.z - me.pos.z) < NADE_DODGE_DZ and (best is None or d < best[0]):
                    best = (d, p, g.get("kind"))
        if len(mine) > 32:
            mine.clear()
        return (best[1], best[2]) if best is not None else None

    def enemy_grenade(s, now, me, act, snap):
        """(custom, Nov 18) Out of a live grenade's blast (nade_danger): the move goes straight away from it, or the
        nearest turn off that line with room (blocked_way); the view and the trigger stay on the fight, so it shoots
        while it runs. edge_guard after it still keeps it off a drop. The owner's Forge World 20261118-180057: frags
        killed three of N1ghtR4ven's 13 deaths and he never moved for one; the bots read no grenade live before."""
        danger = s.nade_danger(now, me, snap)
        if danger is None:
            return
        p, kind = danger
        off = me.pos - p
        if off.flat() > 0.2:
            away = math.atan2(off.y, off.x)
        else:                              # at its feet: back off the way it faces from
            away = me.yaw + math.pi
        T = s.T() if s.map is not None else None
        way = away
        if T is not None and getattr(T, "clearance", None) is not None:
            for turn in (0.0, 0.5, -0.5, 1.0, -1.0, 1.5, -1.5):
                if s.blocked_way(T, me, snap, away + turn) is None:
                    way = away + turn
                    break
        act.forward, act.strafe = math.cos(way - act.yaw), math.sin(way - act.yaw)   # (strafe + = left)
        act.crouch = False
        s.note(f"grenade: out of the blast ({kind or 'grenade'})")

    def obstacle_guard(s, now, me, act, snap):
        """What is right in front of the move, seen before the bot runs into it: blocked_way along the way it moves. In a
        fight (redirect stands aside there, and unstuck turned the strafe only after 0.6 s pushing into the wall): the
        strafe goes the other way, else 30-90 degrees off, else the move into it stops. Walking: round a vehicle
        (redirect does the walls), left as it was if no way round shows (unstuck's turn). A bot holding still in cover
        moves nothing here."""
        if me.vehicle != -1 or getattr(s, "route", None) or getattr(s, "lift_ride", None) or s.planned_jump:
            return
        mag = min(1.0, math.hypot(act.forward, act.strafe))
        if mag < 0.3:
            return
        T = s.T()
        move = act.yaw + math.atan2(act.strafe, act.forward)        # (strafe +1 = left)
        hit = s.blocked_way(T, me, snap, move)
        fight = s.goal[0] == "fight"
        if hit is None or (hit == "wall" and not fight):
            return
        tries = [(act.yaw + math.atan2(-act.strafe, act.forward), "the other way")] if fight and abs(act.strafe) > 0.3 else []
        tries += [(move + k, "round it") for k in (0.52, -0.52, 1.05, -1.05, 1.57, -1.57)]
        for way, how in tries:
            if s.blocked_way(T, me, snap, way) is None:
                rel = way - act.yaw
                act.forward, act.strafe = mag * math.cos(rel), mag * math.sin(rel)
                if how == "the other way":
                    s.strafe_dir, s.next_strafe_flip = -s.strafe_dir, now + 0.5
                s.note(f"{hit} ahead: {how}")
                return
        if fight:
            act.forward = act.strafe = 0.0
            s.note(f"{hit} ahead: hold")

    def no_wall_jump(s, me, act):
        """No jump into a wall at eye height: no jump clears it. A planned jump, a jump standing still and a lip the level
        lacks (the unstuck wiggle's: no wall in the data there) are left alone."""
        if not act.jump or s.planned_jump or me.vehicle != -1 or abs(act.forward) + abs(act.strafe) < 0.3:
            return
        move = act.yaw + math.atan2(act.strafe, act.forward)
        if s.T().clearance(s.feet(me), move, 0.8, height=EYE, waist=False) < 0.6:
            act.jump = False
            s.note("wall ahead: no jump")

    # A pilot pushing on AIR_STALL[0] s without getting AIR_STALL[1] u is stuck: AIR_BACK s backing off and climbing,
    # AIR_OUT s on toward the most open air, and the spot it pushed at stays blocked AIR_BLOCK_S s (AIR_BLOCK_R round)
    # for its probe ("dumb ass banshee stuck again"; live, a Banshee sat 86 s at Sidewinder's red base and another 165 s
    # under the middle arch at full throttle: drive's old recovery backed off twice a spot, then pushed on at the same
    # wall for good)
    AIR_STALL, AIR_BACK, AIR_OUT, AIR_BLOCK_S, AIR_BLOCK_R = (1.5, 0.4), 0.8, 1.6, 30.0, 2.5
    AIR_POCKET, AIR_POCKET_OUT = (4.0, 3.0), 2.0   # (custom, Nov 19) boxed in: (s, u) and the way out's seconds (air_guard)
    # (custom, Nov 19) a trap: AIR_TRAP_N recoveries (stuck, boxed in, backing off) within AIR_TRAP_WIN s and AIR_TRAP_NEAR u
    # make a disc AIR_TRAP_R round them (AIR_TRAP_DZ of its height) its probe keeps out of AIR_TRAP_S s, and an unseen man
    # in it is let go (air_banned). tools/banshee_sim.py, Boneyard: pilots sat 0-3 u/s in the scaffolding west of the
    # middle (256-272, 84-104, the soft kill 1 u over it) 190-370 s of a ride, back in it after every way out
    AIR_TRAP_N, AIR_TRAP_WIN, AIR_TRAP_NEAR, AIR_TRAP_R, AIR_TRAP_DZ, AIR_TRAP_S = 3, 15.0, 6.0, 6.0, 4.0, 120.0

    AIR_WING = 0.7   # u: (custom, Nov 19) a Banshee's wing tips off its middle for the recoveries' probes (wide_clear)

    @staticmethod
    def wide_clear(T, p, yaw, far, floor=None, avoid=(), dzs=(-0.6, 0.0, 0.8)):
        """(custom, Nov 19) Terrain.fly_clear along yaw from p's middle and from its wing tips (AIR_WING to each side):
        the least. Probed through the middle only, a way out read open where its wings caught the walls, and an escaping
        Banshee sat still 40 s at Boneyard's scaffolding (tools/banshee_sim.py)."""
        sx, sy = -math.sin(yaw) * Bot.AIR_WING, math.cos(yaw) * Bot.AIR_WING
        return min(T.fly_clear(Vec(p.x + k * sx, p.y + k * sy, p.z), yaw, far, dzs=dzs, floor=floor, avoid=avoid)
                   for k in (0.0, -1.0, 1.0))

    def air_trap_note(s, now, p):
        """(custom, Nov 19) A recovery at p; the AIR_TRAP_N-th within AIR_TRAP_WIN s and AIR_TRAP_NEAR u makes a trap."""
        recs = [r for r in getattr(s, "air_recs", ()) if now - r[0] < s.AIR_TRAP_WIN] + [(now, p)]
        near = [r[1] for r in recs if (r[1] - p).flat() < s.AIR_TRAP_NEAR]
        if len(near) >= s.AIR_TRAP_N:
            c = Vec(sum(q.x for q in near) / len(near), sum(q.y for q in near) / len(near), sum(q.z for q in near) / len(near))
            s.air_traps = [t for t in getattr(s, "air_traps", ()) if (t[0] - c).flat() > s.AIR_TRAP_R] + \
                [(c, now + s.AIR_TRAP_S)]
            recs = [r for r in recs if (r[1] - p).flat() >= s.AIR_TRAP_NEAR]
            s.note("air: boxed in here again, keeping out of it")
            # back out the way it came: its trail from the newest on, to the first point clear of the trap
            trail = list(reversed(getattr(s, "air_trail", [])))
            way = []
            for t_, q in trail:
                way.append(q)
                if (q - c).flat() > s.AIR_TRAP_R + 1.0:
                    break
            if way and (way[-1] - c).flat() > s.AIR_TRAP_R + 1.0:
                s.air_back = [way, now + s.AIR_BACK_S, now, p]
        s.air_recs = recs

    AIR_TRAIL_S, AIR_TRAIL_STEP, AIR_BACK_S = 25.0, 0.5, 10.0   # (custom, Nov 19) the trail kept and the way back's limit

    def in_nofly(s, p, pad=0.0, floor_band=None):
        """(custom, Nov 19) p in one of the map's no-fly boxes (vehicles.AIR_NOFLY), grown by pad; floor_band: u under
        the box's bottom that count too (a man under it)."""
        for x0, y0, x1, y1, z0, z1 in vehicles.air_nofly(s.base_map()):
            lo = z0 - (floor_band or 0.0)
            if x0 - pad <= p.x <= x1 + pad and y0 - pad <= p.y <= y1 + pad and lo - pad <= p.z <= z1 + pad:
                return True
        return False

    def air_backtrack(s, now, me, act, vtol):
        """(custom, Nov 19) A pilot's trail (every AIR_TRAIL_STEP u it flew, AIR_TRAIL_S s), and the way back along it out
        of a trap that just formed round it (air_trap_note: s.air_back): its points in turn at 0.6 throttle, no guns, no
        boost, until clear of the trap, AIR_BACK_S s, or 2 s without getting nearer. tools/banshee_sim.py, Boneyard: a
        Banshee flew in at 10 u/s through a gap of the scaffolding west of the middle and never found it again from inside
        (every heading of 16, middle and wing tips, shut within 0.2-3.5 u), 110 s still. True when it took over."""
        trail = s.__dict__.setdefault("air_trail", [])
        if not trail or (me.pos - trail[-1][1]).length() >= s.AIR_TRAIL_STEP:
            trail.append((now, me.pos))
        while trail and now - trail[0][0] > s.AIR_TRAIL_S:
            trail.pop(0)
        back = getattr(s, "air_back", None)
        if back is None and s.in_nofly(me.pos) and now >= getattr(s, "nofly_back_at", 0.0):
            # (in the map's no-fly air, vehicles.AIR_NOFLY: back along its trail to the first point out of it)
            way = []
            for t_, q in reversed(trail):
                way.append(q)
                if not s.in_nofly(q, pad=1.0):
                    break
            s.nofly_back_at = now + 3.0
            if way and not s.in_nofly(way[-1], pad=1.0):
                back = s.air_back = [way, now + s.AIR_BACK_S, now, me.pos]
        if back is None:
            return False
        way, until, prog_t, prog_p = back
        while way and (me.pos - way[0]).length() < 0.8:
            way.pop(0)
        if not way or now > until:
            s.air_back = None
            return False
        if (me.pos - prog_p).length() > 0.4:
            back[2], back[3] = now, me.pos
        elif now - prog_t > 2.0:
            s.air_back = None
            return False
        q = way[0]
        act.yaw = math.atan2(q.y - me.pos.y, q.x - me.pos.x)
        act.pitch = max(-0.6, min(0.6, math.atan2(q.z - me.pos.z, max(0.5, (q - me.pos).flat()))))
        act.forward, act.strafe, act.fire = 0.6, 0.0, False
        s.air_unboost(act, vtol, act.yaw)
        if vtol:
            act.vertical = max(-1.0, min(1.0, q.z - me.pos.z))
        s.note("air: out of a trap the way it came")
        return True

    def fly_probe(s, T, p, yaw, far, floor=None, avoid=(), dzs=(-0.6, 0.0, 0.8)):
        """(custom, Nov 19) The pilot's look along yaw: a Reach Banshee's from its middle and wing tips (wide_clear),
        any other craft's from its middle (Terrain.fly_clear). Through its middle only, a Banshee went into gaps of
        Boneyard's structures its wings did not fit and stuck there (tools/banshee_sim.py: rides of 15-20 s, pinned and
        out, again and again)."""
        if s.game == "reach" and getattr(s, "veh_kind", None) == "banshee":
            return s.wide_clear(T, p, yaw, far, floor=floor, avoid=avoid, dzs=dzs)
        return T.fly_clear(p, yaw, far, dzs=dzs, floor=floor, avoid=avoid)

    def air_open(s, T, p, yaw, floor, avoid, need, skip=None):
        """The heading nearest yaw (30-180 degrees off, one side then the other) with `need` u of clear air at the
        craft's height (Terrain.fly_clear), else the clearest one if it beats yaw's by 1 u; None if nothing does.
        skip: a heading not to take again (within 60 degrees of it: the wall it was stuck on)."""
        far = max(12.0, need)                    # (a Sabre's need is 60 u: its 3 s at speed)
        here, best = s.fly_probe(T, p, yaw, far, floor=floor, avoid=avoid), None
        for off in (0.5, -0.5, 1.0, -1.0, 1.6, -1.6, 2.3, -2.3, math.pi):
            w = yaw + off
            if skip is not None and abs(wrap(w - skip)) < 1.05:
                continue
            c = s.fly_probe(T, p, w, far, floor=floor, avoid=avoid)
            if c >= need:
                return w
            if best is None or c > best[0]:
                best = (c, w)
        return best[1] if best is not None and (best[0] > here + 1.0 or skip is not None) else None

    # A ground or hover vehicle's driver looks GROUND_LOOK s ahead at its speed (GROUND_LOOK_U u at least and at most)
    # along where it steers and where it slides; GROUND_NOSE: its centre to its front (INFERRED from live traces Nov 7: at
    # 31 crashes into scenery the centre stopped a median 0.7 u from the wall cells); within GROUND_EASE s of contact the
    # throttle falls with the time left, to GROUND_CRAWL at contact; a turn round a wall is kept GROUND_TURN_S s (no
    # flipping side to side)
    GROUND_LOOK, GROUND_LOOK_U, GROUND_NOSE, GROUND_EASE, GROUND_CRAWL, GROUND_TURN_S = 0.6, (2.0, 6.0), 1.0, 0.5, 0.35, 1.0
    GROUND_OFFS = (0.35, 0.7, 1.05, 1.4)
    GROUND_AIMING = ("aim", "spin", "scan")       # (drive's att: the heading is the gun's, never turned off it)

    def ground_guard(s, me, act, snap):
        """Every ground and hover driver (Warthog, Ghost, Mongoose, tanks), after drive: a short look ahead on the floor it
        drives (Terrain.drive_clear) where it steers and where it is sliding. drive steered only at its next point or a
        man, and nothing looked for walls (live Boneyard and Headlong Nov 7: 31 crashes into scenery in 80 driving
        minutes, in its trips, splatters, aiming and the run on through after a ram). A wall ahead: where the heading is
        the steering, the nearest heading off it that is open (kept a second); where it is the gun's, the push that way is
        dropped (a Ghost's strafe turned the other way). Within GROUND_EASE s of contact, by either look: the throttle
        eased by the time left (GROUND_CRAWL at least), no boost.
        A splatter or charge looks only as far as its man (he may stand by a wall)."""
        v = next((x for x in snap.vehicles if x["handle"] == me.vehicle), None)
        sp = vehicles.spec(v["kind"]) if v else None
        now = getattr(s, "now", 0.0)
        if (not sp or sp["move"] not in ("ground", "hover") or getattr(s, "seat", "driver") != "driver"
                or now < getattr(s, "exit_until", 0.0) or now < getattr(s, "reverse_until", 0.0)
                or math.hypot(act.forward, act.strafe) < 0.3 or not math.isfinite(me.pos.x + me.pos.y + me.pos.z)):
            return
        T = s.T()
        if not hasattr(T, "drive_clear"):
            return
        hover = sp["move"] == "hover"
        att = getattr(s, "att", None) or [None]
        speed = me.vel.flat()
        look = min(s.GROUND_LOOK_U[1], max(s.GROUND_LOOK_U[0], s.GROUND_NOSE + s.GROUND_LOOK * speed))
        to = math.hypot(att[2] - me.pos.x, att[3] - me.pos.y) if len(att) >= 4 and att[2] is not None else None
        if att[0] in ("splatter", "charge") and to is not None:
            look = min(look, to + 0.5)
        # a trip's next point (vnav's, its line on the vehicle's ground): turned off only for a wall short of it; a wall
        # past it (the corner it turns at) only slows it
        steer_look = min(look, to + 0.5) if att[0] in ("path", "retreat") and to is not None else look
        ease_d = s.GROUND_NOSE + s.GROUND_EASE * speed     # (contact within GROUND_EASE s)
        kw = tank_ground(v, T)                # (custom, Nov 13: a tank's look on a tank's ground)
        clear = lambda yaw, far=look: T.drive_clear(me.pos, yaw, far, **kw)
        hit = lambda d, far=look: d if d < far - 1e-6 else math.inf     # (far: nothing in the way that far)
        near = math.inf
        if att[0] in s.GROUND_AIMING:
            # the heading is the gun's: each push checked on its own (forward along it, a hover's strafe across it)
            if abs(act.forward) >= 0.2:
                d = hit(clear(act.yaw if act.forward > 0 else act.yaw + math.pi))
                if d < ease_d:
                    act.forward = 0.0
                    s.note("vehicle: wall ahead, holding")
            if hover and abs(act.strafe) >= 0.2:
                side = act.yaw + math.copysign(math.pi / 2, act.strafe)
                d = clear(side)
                if d < ease_d:
                    if clear(side + math.pi) >= ease_d:
                        act.strafe, s.strafe_dir = -act.strafe, -s.strafe_dir
                        s.note("vehicle: wall beside, strafing the other way")
                    else:
                        act.strafe = 0.0
        elif act.forward > 0:
            move = act.yaw + (math.atan2(act.strafe, act.forward) if hover else 0.0)
            d = clear(move)
            if d < steer_look:
                turn = getattr(s, "ground_turn", None)
                side = turn[1] if turn is not None and now < turn[0] else 0.0
                best = (min(d, steer_look), 0.0)
                for off in s.GROUND_OFFS:
                    for o in ((off, -off) if side >= 0 else (-off, off)):
                        c = clear(move + o, steer_look)
                        if c > best[0] + 0.25:
                            best = (c, o)
                    if best[0] >= steer_look:
                        break
                if best[1]:
                    act.yaw += best[1]
                    s.ground_turn = (now + s.GROUND_TURN_S, math.copysign(1.0, best[1]))
                    s.note("vehicle: wall ahead, steering round")
                    d = clear(act.yaw + (math.atan2(act.strafe, act.forward) if hover else 0.0))
            near = min(near, hit(d))
        if speed > 2.0:                                    # where it is sliding (a Ghost drifts on, a Warthog runs wide)
            near = min(near, hit(clear(math.atan2(me.vel.y, me.vel.x))))
        # (the throttle by how soon: full at GROUND_EASE s from contact, GROUND_CRAWL at contact)
        cap = max(s.GROUND_CRAWL, (near - s.GROUND_NOSE) / max(0.5, s.GROUND_EASE * speed))
        if near < ease_d and act.forward > cap:
            act.forward = cap
            if hover:
                act.strafe = max(-cap, min(cap, act.strafe))
            if act.fire2:                                  # no boost into it (Bot.boost sends it as vertical in Reach)
                act.fire2 = False
                if s.game == "reach":
                    act.vertical = 0.0
            s.tboost_until = 0.0
            s.note("vehicle: wall close, easing off")

    def air_unboost(s, act, vtol, way=None):
        """(custom, Nov 15) air_guard stepped in: Reach's boost let go (it held a bot Banshee into Boneyard's back wall
        for 13 s, then the bot got out: bug report 20261115-200228), and a run's way out turned to the open heading the
        guard found (way), so the next tick's way out does not point it back at the wall."""
        if s.game == "reach" and act.fire2:
            act.fire2 = False
            if not vtol:
                act.vertical = 0.0
        run = getattr(s, "air_run", None)
        if way is not None and run is not None and run[0] == "out":
            run[3] = way

    OOB_OUT_R = (1.5, 3.0, 5.0, 8.0, 12.0, 20.0, 30.0, 45.0)   # u: how far an aircraft out of bounds looks for a way in
    OOB_OUT_HOLD = 1.0                        # s: the way out kept while it stays the way out (no flip each tick)

    def oob_escape(s, now, T, me, act, floor, vtol):
        """(custom, Nov 19) An aircraft inside one of the map's kill volumes or within its body of one (Terrain.kill_hit:
        a soft kill's countdown running, or about to) flies out by the shortest open way: the nearest point clear of them, of 16
        headings at OOB_OUT_R, the level open to it on the way (fly_clear, without the probe's out of bounds discs: from
        inside one every heading read blocked), or under it when the floor leaves room. Full throttle, no guns, no
        boost; held OOB_OUT_HOLD s. Before, the probe's avoid discs blocked every heading from inside, air_guard backed
        off with the nose on the wall it had stopped at, and the countdown ran out (tools/banshee_sim.py, Boneyard: a
        Banshee reversed into the soft kill box over the blue base's roof, 2.4 z inside a box from 0.8 z, 5 s backing
        off in place, dead). True when it took over."""
        import numpy as np
        if not hasattr(T, "kill_hit") or not T.has_kill_volumes():
            return False
        p = me.pos

        def inside(P):
            # (each point by its own height: Terrain.kill_hit, the volumes grown by the craft's body, KILL_PAD)
            P = np.asarray(P, float).reshape(-1, 3)
            hit = np.zeros(len(P), bool)
            for z in np.unique(P[:, 2]):
                k = P[:, 2] == z
                hit[k] = T.kill_hit(P[k, 0], P[k, 1], float(z))
            return hit
        if not inside((p.x, p.y, p.z))[0]:
            s.oob_out = None
            return False
        held = getattr(s, "oob_out", None)
        # (custom, Nov 19) no headway on the way picked (under 0.3 u in 1.5 s): that heading is given up for this escape
        fails = s.__dict__.setdefault("oob_fails", [])
        prog = getattr(s, "oob_prog", None)
        if held is None or prog is None or prog[2] is not held:
            s.oob_prog = (now, p, held)
        elif now - prog[0] > 1.5:
            if (p - prog[1]).flat() < 0.3 and held[0] == "way":
                fails.append((held[3], now + 10.0))
                held = None
            s.oob_prog = (now, p, held)
        fails[:] = [f for f in fails if f[1] > now]
        if held is None or now >= held[1] or inside(held[2])[0]:
            yaws = [k * math.pi / 8 for k in range(16)]
            room = p.z - floor
            # (level, or lower where the floor leaves room: over a kill box on a roof and over the safe top at once, every
            # level way out is still out; down and out together is the way)
            dzs = [0.0] + [-d for d in (2.0, 4.0, 6.0, 9.0) if room - d > 0.8]
            pts = [(p.x + math.cos(y) * r, p.y + math.sin(y) * r, p.z + dz) for dz in dzs for r in s.OOB_OUT_R
                   for y in yaws]
            # (only where nothing of the level is under it: Boneyard's blue base reads as walls under a craft over it, and
            # a "down" there pressed it on the roof until the countdown ran out)
            under = T.aim_hit(p, me.yaw, -math.pi / 2, reach=9.0) if hasattr(T, "aim_hit") else None
            open_down = (p.z - under.z - 0.8) if under is not None else room
            downs = [(p.x, p.y, p.z - d) for d in (1.0, 2.0, 3.0, 5.0, 8.0) if room - d > 0.8 and open_down - d > 0.0]
            out = ~inside(pts + downs)
            per = len(s.OOB_OUT_R) * 16
            cands = []
            for k, ok in enumerate(out[:len(pts)]):
                if ok:
                    dz, r, y = dzs[k // per], s.OOB_OUT_R[(k % per) // 16], yaws[k % 16]
                    cands.append(((math.hypot(r, dz), abs(wrap(y - me.yaw))), y, pts[k], dz, r))
            cands.sort(key=lambda c: c[0])
            # (the nearest whose way the level leaves open: probed in that order, the first that passes)
            cands = [c for c in cands if all(abs(wrap(c[1] - f[0])) > math.pi / 9 for f in fails)]
            best = next((c[:4] for c in cands if s.wide_clear(T, p, c[1], c[4], floor=floor) >= c[4]), None)
            down = next((d for d, ok in zip(downs, out[len(pts):]) if ok), None)
            if down is not None and (best is None or p.z - down[2] < best[0][0]):
                s.oob_out = ("down", now + s.OOB_OUT_HOLD, down)
            elif best is not None:
                s.oob_out = ("way", now + s.OOB_OUT_HOLD, best[2], best[1], best[3])
            else:
                s.oob_out = None
                return False
        held = s.oob_out
        act.fire = False
        s.air_unboost(act, vtol, held[3] if held[0] == "way" else None)   # (Reach's boost let go, its vertical too)
        if held[0] == "down":
            act.forward, act.strafe, act.pitch = 0.6, 0.0, -0.9
            if vtol:
                act.vertical = -1.0
            s.note("air: in a kill zone, down out of it")
        else:
            act.yaw, act.forward, act.strafe = held[3], 1.0, 0.0
            # (down to its height on the way when the way out is lower)
            drop = held[4] if len(held) > 4 else 0.0
            act.pitch = math.atan2(drop, max(1.0, (Vec(held[2][0], held[2][1], 0) - Vec(p.x, p.y, 0)).flat())) \
                if drop < 0 else max(-0.3, min(0.3, act.pitch))
            if vtol:
                act.vertical = -1.0 if drop < 0 else 0.5
            s.note("air: in a kill zone, out the nearest way")
        return True

    def air_guard(s, me, act, snap):
        """Every flyer's driver (Banshee, Hornet, Falcon, any "air" vehicle): a short-sighted LiDAR ahead every tick and a
        stall detector. The probe (Terrain.fly_clear along where it flies, 4-12 u by its speed, at its height, 0.6 u
        under and 0.8 u over): a hit ahead climbs over it where the air above is open, else turns to the nearest open
        heading, else backs off. Stuck (AIR_STALL): backs off climbing, turns to open air, and the spot stays blocked to
        its probe. Then the old rule: at speed it keeps 2 u over the highest floor within 6 u of it and of the point 6 u
        on (its height came from the floor right under it, the ground 30 u down beside the spire's top, and its attack
        passes went in 3-6 u under the top's level): pull up and ease off. Setting down at its destination (drive's
        s.landing: the guard held a Banshee 1.5-6 u over the core's top, never low enough to get out, 200 s, live match
        220515): the probe looks only as far as the spot, at its height and over it, and the floors' rule is off."""
        v = next((x for x in snap.vehicles if x["handle"] == me.vehicle), None)
        sp = vehicles.spec(v["kind"]) if v else None
        now = getattr(s, "now", 0.0)
        if (not sp or sp["move"] != "air" or getattr(s, "seat", "driver") != "driver"
                or now < getattr(s, "exit_until", 0.0) or not math.isfinite(me.pos.x + me.pos.y + me.pos.z)):
            return
        T = s.T()
        vtol, landing = sp.get("vtol"), getattr(s, "landing", False)
        floor = me.pos.z - T.height_over(me.pos.x, me.pos.y, me.pos.z)
        s.air_blocks = [b for b in getattr(s, "air_blocks", ()) if b[2] > now]
        avoid = [(b[0], s.AIR_BLOCK_R) for b in s.air_blocks] + T.oob_avoid()   # (and out of bounds: brain/oob.py)
        # (custom, Nov 19) where it was boxed in again and again (air_trap_note): kept out of, never while in one
        s.air_traps = [t for t in getattr(s, "air_traps", ()) if t[1] > now]
        avoid += [(t[0], s.AIR_TRAP_R, s.AIR_TRAP_DZ) for t in s.air_traps if (me.pos - t[0]).flat() > s.AIR_TRAP_R]
        if not s.in_nofly(me.pos):                # (custom, Nov 19: the map's no-fly air, vehicles.AIR_NOFLY)
            avoid += [("box",) + tuple(bx) for bx in vehicles.air_nofly(s.base_map())]
        if not landing and s.air_backtrack(now, me, act, vtol):     # (custom, Nov 19: out of a trap the way it came)
            return
        if not landing and s.oob_escape(now, T, me, act, floor, vtol):     # (custom, Nov 19: in a kill volume: out first)
            return

        def climb():
            act.pitch = max(act.pitch, 0.45)
            if vtol:
                act.vertical = 1.0
        up_ok = lambda yaw: T.fly_clear(me.pos, yaw, 1.5, dzs=(1.0, 2.0, 3.0), floor=me.pos.z - 0.5, start=0.0) >= 1.5
        kind = vehicles.kind_of(v["kind"])
        cl = vehicles.clearance(kind, s.base_map())  # (custom, Nov 19: the map's own where the player flew it, CLEARANCE_MAP)
        env = vehicles.envelope(s.map.get("name"))   # (his flying on this map: vehicles.AIR_ENVELOPE)
        # (seconds since it got in, or since it last sat waiting for crew: hold_for_crew)
        t_in = now - max(getattr(s, "seat_since", now), getattr(s, "air_held", -1e9))
        style, lift = vehicles.TAKE_OFF.get(kind, ("forward", 0.5))
        if not landing and style == "up" and me.pos.z - floor < lift and t_in < 12.0:
            # the player's Falcon take-off: straight up first, then off
            # (vehicles.TAKE_OFF)
            act.forward = act.strafe = 0.0
            act.vertical = 1.0
            s.note("air: taking off, straight up")
            return
        boarded = (me.vehicle, getattr(s, "seat_since", None))
        launching = getattr(s, "air_launch", (None,))[0] == boarded
        if not landing and style == "forward" and t_in < vehicles.TAKE_OFF_S and (me.pos.z - floor < 1.5 or launching):
            # (from the ground only, held through its first seconds: one already aloft is no take-off)
            # it launches by itself: the nose up at once, and its way out the open air (vehicles.TAKE_OFF)
            act.pitch = max(act.pitch, lift)
            launch = getattr(s, "air_launch", None)
            if launch is None or launch[0] != boarded:
                need = max(12.0, cl["ttc"] * sp["speed"])
                w = act.yaw if T.fly_clear(me.pos, act.yaw, need, floor=floor, avoid=avoid) >= need else \
                    s.air_open(T, me.pos, act.yaw, floor, avoid, need)
                launch = s.air_launch = (boarded, act.yaw if w is None else w)
            act.yaw = launch[1]
            s.note("air: taking off toward open air")
        rec = getattr(s, "air_rec", None)
        if rec is None or now >= rec[1]:
            # (aloft only: one sat on the ground is drive's to get out of after 4 s, as before; just boarded, a Falcon
            # spools up 2 s before it climbs: live, tools/falcon_probe.py)
            push = act.forward > 0.5 and not landing and now - getattr(s, "seat_since", now) > 3.0 and me.pos.z - floor > 1.0
            st = getattr(s, "air_still", None)
            if not push or st is None or dist(me.pos, st[1]) > s.AIR_STALL[1]:
                s.air_still = (now, me.pos) if push else None
            elif now - st[0] > s.AIR_STALL[0]:
                into = act.yaw
                spot = me.pos + Vec(math.cos(into), math.sin(into), 0.0) * 1.5
                s.air_blocks.append((spot, into, now + s.AIR_BLOCK_S))
                avoid.append((spot, s.AIR_BLOCK_R))
                out = s.air_open(T, me.pos, into, floor, avoid, 6.0, skip=into)
                # (custom, Nov 19: no backing when behind is shut too, a wall or out of bounds: straight to the way out)
                back = s.AIR_BACK if T.fly_clear(me.pos, into + math.pi, 3.0, floor=floor, avoid=avoid) >= 2.0 else 0.0
                s.air_rec = rec = (now + back, now + back + s.AIR_OUT, into if out is None else out, into)
                s.air_still = None
                s.air_trap_note(now, me.pos)
            # (custom, Nov 19) boxed in: under AIR_POCKET[1] u from where it was AIR_POCKET[0] s ago with its throttle
            # either way (the stall above needs it pushing on and still: a pilot rocking between its man and the probe's
            # back-off moved enough each second), out the most open of 16 headings, AIR_POCKET_OUT s, no backing first.
            # tools/banshee_sim.py, Boneyard by the blue base: 80 s of one ride backing off in one pocket
            moving = abs(act.forward) > 0.3 and not landing and now - getattr(s, "seat_since", now) > 3.0
            pk = getattr(s, "air_pocket", None)
            if not moving or pk is None or dist(me.pos, pk[1]) > s.AIR_POCKET[1]:
                s.air_pocket = (now, me.pos) if moving else None
            elif now - pk[0] > s.AIR_POCKET[0]:
                ways = [(s.wide_clear(T, me.pos, k * math.pi / 8, 15.0, floor=floor, avoid=avoid), k * math.pi / 8)
                        for k in range(16)]
                best = max(ways, key=lambda w: (w[0], -abs(wrap(w[1] - act.yaw))))[1]
                s.air_rec = rec = (now, now + s.AIR_POCKET_OUT, best, best)
                s.air_pocket = None
                s.air_trap_note(now, me.pos)
                s.note("air: boxed in, out the most open way")
        if rec is not None and now < rec[1]:
            # (a Banshee backed off 0.9 u in a second on full reverse, live Sidewinder at 33 s: it does back up)
            back = now < rec[0]
            act.yaw, act.forward, act.strafe, act.fire = (rec[3], -1.0, 0.0, False) if back else (rec[2], 0.8, 0.0, False)
            s.air_unboost(act, vtol, rec[2])
            if up_ok(act.yaw):
                climb()
            s.note("air: stuck, backing off" if back else "air: stuck, out to open air")
            return
        if abs(act.forward) + abs(act.strafe) >= 0.3:
            move = act.yaw + math.atan2(act.strafe, act.forward) if vtol else act.yaw
            # as far ahead as the player keeps open at this speed (vehicles.CLEARANCE ttc: 2.5 s in a Banshee, 3 s in
            # a Sabre; the old 12 u at most was 0.6 s of a Sabre's flight)
            look = max(4.0, min(AIR_LOOK_MAX, 2.0 + cl["ttc"] * me.vel.flat()))
            dest = getattr(s, "air_dest", None)
            if landing and dest is not None:
                # setting down: only what stands between it and the spot (over Spire's core the stand's ring and pillars
                # read solid 0.2-2.4 u round it at the craft's height: a full probe would never let it land)
                look = min(look, (dest - me.pos).flat())
            d = look if look < 0.5 else s.fly_probe(T, me.pos, move, look, dzs=(0.0, 0.8) if landing else (-0.6, 0.0, 0.8),
                                                    floor=floor, avoid=avoid)
            if d < look:
                # throttle eased only within a second of contact (or 3 u): replayed over tonight's live pilots the probe
                # fired on 41% (Sidewinder) and 16% (Spire) of their fast free-flight rows, 35-46% of those 1+ s out
                # (logs/tmp/airprobe_replay.py); a person flying low climbs and swerves at speed
                ease = 0.3 if d < 3.0 else 0.6 if d < me.vel.flat() else 1.0
                # (not over the map's roof: climbing over the spire top's crown into its soft kill, a replayed Falcon
                # pressed 20 s at it held under the roof, never turning: air_roof_guard)
                if (up_ok(move) and T.fly_clear(me.pos + Vec(0, 0, 3.0), move, look, floor=floor, avoid=avoid) > d + 1.0
                        and me.pos.z + 3.0 <= T.air_roof(me.pos.x, me.pos.y) - s.roof_margin(T, me.pos.x, me.pos.y)[0]):
                    climb()
                    act.forward, act.strafe = max(-ease, min(ease, act.forward)), act.strafe * 0.5
                    s.air_unboost(act, vtol)
                    s.note("air: wall ahead, climbing over")
                else:
                    # the turn it took is held a second while it stays open (the goal's heading every tick flipped it
                    # east-west at Sidewinder's red base in tools/test_air_stuck.py: glitching)
                    turn = getattr(s, "air_turn", None)
                    need = min(look, d + 3.0)
                    w = turn[0] if turn is not None and now < turn[1] and \
                        s.fly_probe(T, me.pos, turn[0], need, floor=floor, avoid=avoid) >= need else \
                        s.air_open(T, me.pos, move, floor, avoid, need)
                    if w is not None and (turn is None or w != turn[0]):
                        s.air_turn = (w, now + 1.0)
                    ways = [(s.wide_clear(T, me.pos, k * math.pi / 8, 8.0, floor=floor, avoid=avoid), k * math.pi / 8)
                            for k in range(16)] if w is None and not vtol else []
                    most = max(ways, key=lambda q: (q[0], -abs(wrap(q[1] - move)))) if ways else (0.0, move)
                    if w is None and most[0] >= 2.0:
                        # (custom, Nov 19) no heading open as far as it wants: the most open one (of 16, 8 u), at
                        # 0.6 throttle, the turn held a second as any (air_turn), not backing off. Backing off unlooked
                        # took tools/banshee_sim.py's Banshees 26 u out past Boneyard's safe zone, the countdown run out;
                        # turning out at a crawl held them under 3 u/s (a Banshee turns fastest slow, but not stopped)
                        act.yaw, act.forward, act.strafe = most[1], 0.6, 0.0
                        s.air_turn = (most[1], now + 1.0)
                        s.air_unboost(act, vtol, most[1])
                        s.note("air: shut ahead, out the most open way")
                    elif w is None:
                        act.forward, act.strafe = -1.0, 0.0
                        s.air_unboost(act, vtol)
                        s.note("air: wall ahead, backing off")
                        if now - getattr(s, "air_back_t", -9.0) > 2.0:
                            s.air_back_t = now
                            s.air_trap_note(now, me.pos)
                    else:
                        if vtol:                    # (a Falcon keeps its facing for its gunners: the stick turns)
                            m = math.hypot(act.forward, act.strafe) * min(1.0, ease + 0.2)
                            act.forward, act.strafe = m * math.cos(w - act.yaw), m * math.sin(w - act.yaw)
                        else:
                            act.yaw, act.forward = w, min(act.forward, ease + 0.2)
                        s.air_unboost(act, vtol, w)
                        s.note("air: wall ahead, turning to open air")
        if landing:
            return
        # (the height rules below hold when slow too: under 3 u/s they were skipped and a replayed H2A Hornet crept
        # 0.5 u over Bloodline's floor for 5 s, tools/air_replay.py; the side push needs its heading from its speed)
        slow = me.vel.flat() < 3.0
        # its room at the sides (vehicles.CLEARANCE near, the player's: a Banshee 8.4 u, a Falcon 4.6 u, a Sabre 25 u
        # off anything 9 times in 10): the nearest thing beside it inside that pushes it off, the more the nearer
        head = math.atan2(me.vel.y, me.vel.x)
        dmin, off = min((T.fly_clear(me.pos, head + o, cl["near"], floor=floor, avoid=avoid), o) for o in AIR_SIDES)
        diving = (getattr(s, "att", None) or [None])[0] == "run"
        if not slow and dmin < cl["near"] * (0.5 if diving else 1.0):   # (on a run only what is close: it swung the nose off him)
            push, away = 1.0 - dmin / cl["near"], head + off + math.pi
            if vtol:
                act.forward = max(-1.0, min(1.0, act.forward + 0.6 * push * math.cos(away - act.yaw)))
                act.strafe = max(-1.0, min(1.0, act.strafe + 0.6 * push * math.sin(away - act.yaw)))
            else:
                act.yaw += max(-0.6, min(0.6, wrap(away - act.yaw))) * 0.5 * push
            if push > 0.5:                       # (within half its room: the boost let go)
                s.air_unboost(act, vtol)
            s.note("air: too near something, easing off")
        if (getattr(s, "att", None) or [None])[0] in ("run", "pass"):
            # an attack run (air_pass): only the ground on its own path counts, AIR_PULL_S along the nose at its speed
            # (a dive goes down to him; the travel rule below held it 6.8 u over every roof near its line)
            spd, cp = max(me.vel.length(), 4.0), math.cos(act.pitch)
            # (custom, Nov 20) a Reach bomber diving on its man: the ground at his feet is where its nose is meant to
            # be, so the look stops AIR_BOMBER_PULL_SPARE u short of him (never under AIR_PULL_MIN_S of flight). The
            # owner, live Boneyard 20261120-164229: "it gets a glimpse of one shoots at it then flicks away ... by
            # shooting then gaining height it moves its reticle upwards"; its view left its man within 1.2 s 39 times,
            # 18 of them on this pull-out, 10.5 u over him and 17 u off
            reach = spd * AIR_PULL_S
            run = getattr(s, "air_run", None)
            tb = s.per.beliefs.get(run[1]) if (s.reach_bomber() and run is not None and run[0] == "in"
                                               and isinstance(run[1], int)) else None
            if tb is not None:
                reach = min(reach, max(spd * AIR_PULL_MIN_S, dist(me.pos, tb.pos) - AIR_BOMBER_PULL_SPARE))
            for k in range(1, int(AIR_PULL_S / 0.2) + 1):
                f = k * 0.2 * spd
                if f > reach:
                    break
                p = Vec(me.pos.x + math.cos(act.yaw) * cp * f, me.pos.y + math.sin(act.yaw) * cp * f,
                        me.pos.z + math.sin(act.pitch) * f)
                # (where a player flew the map: those runs' lowest pull-out, vehicles.AIR_ENVELOPE run_floor)
                # (custom, Nov 25) a Reach bomber's dive on its man: AIR_RUN_FLOOR only. Spire's run_floor of 4 u is
                # over the look's last point, AIR_BOMBER_PULL_SPARE short of him, on any dive under 53 deg, so every
                # run ended 1.2 s of flight + 5 u out: live Spire 20261125-175509 at 12-17 u/s, 18 runs pulled out
                # 19-32 u off (2 within the bomb's 18 u), a line to the man on 100% of most runs' rows, no bomb
                if T.height_over(p.x, p.y, p.z) < (AIR_RUN_FLOOR if tb is not None else
                                                   max(AIR_RUN_FLOOR, (env or {}).get("run_floor", 0.0))):
                    act.pitch = max(act.pitch, 0.35)
                    run = getattr(s, "air_run", None)
                    if run is not None and run[0] == "in":
                        run[:] = ["out", run[1], now, act.yaw]   # the run ends: on, climbing
                    s.air_unboost(act, vtol)
                    s.note("air: the ground on the run, pulling out")
                    break
            return
        # a face on its way within AIR_LOOK_MAX (a wall up to a deck over it: the spire under its top) is climbed to the
        # deck's height and its over before it gets there; a VTOL, which climbs AIR_VTOL_CLIMB u/s whatever its speed,
        # slows so that it makes it. Live 20261105-201917 at 310.5 s the Falcon to the core went level into the spire's
        # side at 13.7 u/s, 9 u under its top (060020, 151837 the same spot): the probe and the floor rule each saw the
        # face a second out, too late at 3 u/s up. (A deck with open air under it on its line is a ceiling: no face.)
        # VTOLs travelling only: a Banshee climbs on its nose at its speed (Spire's replayed Banshee: no strike on the
        # side either way), and its pocket escapes are the stall recovery's (test_air_stuck: out in 8.6 s with this on)
        way = head
        face = T.fly_clear(me.pos, way, AIR_LOOK_MAX, floor=floor, avoid=avoid) if vtol and not slow else AIR_LOOK_MAX
        if face < AIR_LOOK_MAX:
            # (only decks it can fly over under the map's roof: the spire top's middle block, 3 u under Spire's safe box
            # top, is a wall the probe's rule takes it round; the ring deck round it is the top to climb to)
            fx, fy = me.pos.x + math.cos(way) * (face + 1.5), me.pos.y + math.sin(way) * (face + 1.5)
            deck = T.top_near(fx, fy, 2.0, zmax=T.air_roof(fx, fy) - s.roof_margin(T, fx, fy)[0] - cl["over"] + 1.0)
            need = deck + cl["over"] - me.pos.z if math.isfinite(deck) and deck > me.pos.z else 0.0
            if need > 0.0:
                climb()
                if vtol:
                    ok = face * AIR_VTOL_CLIMB / (need + 2.0)   # the speed its climb makes the deck at (2 u spare: it slows late)
                    if me.vel.flat() > ok:
                        k = max(0.25, ok / max(me.vel.flat(), 1.0))
                        act.forward, act.strafe = act.forward * k, act.strafe * k
                s.note("air: a face ahead, climbing to its top first")
        # over every floor it will pass in its look ahead by the player's height (CLEARANCE over: 6.8 u in a Banshee,
        # 4.7 in a Falcon, 18.5 in a Sabre; was 2 u over the floors within 6 u, here and 6 u on)
        reach = min(AIR_LOOK_MAX, max(6.0, cl["ttc"] * me.vel.flat()))
        # ... on its own line (2 u of it, not 6: every roof beside the line held it), and the throttle eased only when it
        # is about to touch one. Replayed (Shrine Banshee, tools/air_replay.py) the old 6 u rule fired on 40% of its
        # ticks, half throttle each time
        # (floors up to AIR_CEIL over it only: one higher is a ceiling over it, the fly_clear probe's. Exile's crashed
        # ship 5 u over a replayed Banshee read as a floor to climb over: it pulled up into it on 70% of its ticks)
        # (where it is, only the floor under it: a slope 2 u beside it, just over it, held a replayed Exile Banshee
        # climbing along the slope at half throttle for 20 s; what is beside it is the side push's)
        # (but a deck high over it with a wall under it on its line is no ceiling: the face it would fly into. Spire's
        # top read as a ceiling and every Falcon to the core flew level into the spire's side at -31, 9 u under it,
        # live 20261105-201917 at 310.5 s (and 060020, 151837); 21316aa's zmax. Its line at its height clear only to
        # short of the point: that point's floors count at any height. Nor one under where it is going (air_dest): the
        # spire top's deck overhangs its side, open under it at the craft's height, and a replayed Falcon to the core
        # under it struck its rim with its body)
        line = T.fly_clear(me.pos, act.yaw, reach + 2.0, floor=floor, avoid=avoid)
        dest = getattr(s, "air_dest", None)
        cap = max(me.pos.z + AIR_CEIL, dest.z + 1.0 if dest is not None else -math.inf)
        # (inside the flown envelope, as far off the spire as flown at this height: only floors it could hit flying
        # on count, not the decks over it. The blocked line made the spire's top the floor to clear: "a structure by us,
        # pull up" on 2818 of a Banshee's rows, 1.9 u/s, live Spire 20261106-185412)
        kept = env is not None and math.hypot(me.pos.x - env["axis"][0], me.pos.y - env["axis"][1]) >= \
            vehicles.envelope_min_r(env, me.pos.z)
        top = max([me.pos.z - T.height_over(me.pos.x, me.pos.y, me.pos.z)] +
                  [T.top_near(me.pos.x + math.cos(act.yaw) * reach * f, me.pos.y + math.sin(act.yaw) * reach * f, 2.0,
                              zmax=None if line < reach * f + 2.0 and not kept else cap) for f in (1 / 3, 2 / 3, 1.0)])
        want_z = top + (1.0 if slow else cl["over"])
        if me.pos.z < want_z and line >= reach and hasattr(T, "kill_hit") and T.has_kill_volumes() and bool(
                T.kill_hit([me.pos.x + math.cos(act.yaw) * reach * f for f in (0.0, 1 / 3, 2 / 3, 1.0)],
                           [me.pos.y + math.sin(act.yaw) * reach * f for f in (0.0, 1 / 3, 2 / 3, 1.0)],
                           min(want_z, me.pos.z + 2.5), safes=False).any()):
            # (custom, Nov 19) over it is a kill volume (Boneyard's soft kill from 0.3 u over its decks) and its own line
            # is open at its height: on by it level, not pulling up at half throttle into the kill guard's cap.
            # tools/banshee_sim.py: "a structure by us, pull up" and "a kill zone over the climb, level" on 724 and 1500
            # of a 320 s ride's rows, 2.4 u/s, 2 kills
            s.note("air: a structure by us under a kill zone, on by it level")
        elif me.pos.z < want_z:   # (slow: a Falcon hovers low for its gunners)
            act.pitch = max(act.pitch, 0.35)
            if me.pos.z < top + 1.0:
                act.forward = min(act.forward, 0.5)
            if sp.get("vtol"):
                act.vertical = 1.0
            s.note("air: a structure by us, pull up")

    SPIRE_TOP_R = 8.0     # u: a destination this near the flown envelope axis is up on the top (the core's deck)

    def spire_approach(s, me, act, snap):
        """A pilot going up onto the top of a spire a player flew (vehicles.AIR_ENVELOPE: its axis and how near it was
        flown at each height) comes in from outside, as that flight did: under the top and nearer its axis than it was
        flown there, straight out past the top's edge, level; just outside it, up past the top's level before going in
        over it. Only for a destination up on the top (a runner's core); attack runs keep air_guard's. Live Spire
        20261106-225937: a bot's Falcon to the core flew up under the deck and stayed 140 s, 3237 of 3487 rows nearer
        the axis than that flight ever came, "a structure by us, pull up" 3262 times, never over the top."""
        v = next((x for x in snap.vehicles if x["handle"] == me.vehicle), None)
        sp = vehicles.spec(v["kind"]) if v else None
        env = vehicles.envelope(s.map.get("name")) if s.map else None
        dest = getattr(s, "air_dest", None)
        if (not sp or sp["move"] != "air" or env is None or dest is None or getattr(s, "seat", "driver") != "driver"
                or not math.isfinite(me.pos.x + me.pos.y + me.pos.z)):
            return
        ax, ay = env["axis"]
        if math.hypot(dest.x - ax, dest.y - ay) > s.SPIRE_TOP_R or dest.z < me.pos.z + 1.5:
            return                                   # not going up onto the top (or above it already)
        T = s.T()
        if me.pos.z - T.height_over(me.pos.x, me.pos.y, me.pos.z) > dest.z - 3.0:
            return                                   # over the top's own floor: setting down on it
        # the top's edge: the farthest out he kept from me up to just over the top's level
        rim = max([r for z0, z1, r in env["bands"] if z1 > me.pos.z and z0 < dest.z + 2.0] or [0.0])
        if rim <= 0.0:
            return
        r = math.hypot(me.pos.x - ax, me.pos.y - ay)
        out = math.atan2(me.pos.y - ay, me.pos.x - ax)
        if r < rim + 1.0:
            act.yaw, act.forward, act.strafe, act.pitch = out, 0.7, 0.0, 0.0
            if sp.get("vtol"):
                act.vertical = 0.0                   # (level: a climb here is into the deck over it)
            s.note("air: under the spire's top, out past its edge first")
        elif r < rim + 4.0:
            if math.cos(act.yaw - out) < -0.3:       # heading in: not yet, up first
                act.forward = 0.0
            act.pitch = max(act.pitch, 0.45)
            if sp.get("vtol"):
                act.vertical = 1.0
            s.note("air: up past the spire top's edge before going in")

    def air_roof_guard(s, me, act, snap):
        """The last word on an aircraft's height: never over the map's roof (Terrain.air_roof: the safe zone's top, a
        kill volume's bottom) less AIR_ROOF_M. Over it: nose down, a VTOL sinks; within 1.5 u of it: no climb (a VTOL
        holds). After air_guard, whose climbs (a wall ahead, a structure by us) took Spire's Falcons over the safe box
        into the soft kill."""
        v = next((x for x in snap.vehicles if x["handle"] == me.vehicle), None)
        sp = vehicles.spec(v["kind"]) if v else None
        if not sp or sp["move"] != "air" or getattr(s, "seat", "driver") != "driver" or not hasattr(s.T(), "air_roof"):
            return
        lim = s.air_ceiling(me.pos.x, me.pos.y, s.T())
        if me.pos.z > lim:
            act.pitch = min(act.pitch, -0.3)
            if sp.get("vtol"):
                act.vertical = -1.0
            s.note("air: the map's roof over us, down")
        elif me.pos.z > lim - s.roof_margin(s.T(), me.pos.x, me.pos.y)[1]:   # (custom, Nov 18: a soft roof's band)
            act.pitch = min(act.pitch, 0.0)
            if sp.get("vtol"):
                act.vertical = min(getattr(act, "vertical", 0.5), 0.5)
            s.climb_capped = getattr(s, "now", 0.0)                         # (custom, Nov 19: air_pass's way out)
        s.kill_climb_guard(me, act, sp)

    KILL_LOOK_S = (0.3, 0.6, 0.9, 1.2)   # s: (custom, Nov 19) the climb's path looked along for a kill volume

    def kill_climb_guard(s, me, act, sp):
        """(custom, Nov 19) No climb into a kill volume over the way ahead: the path the nose now points (act.yaw / pitch)
        at its speed (4 u/s at least), KILL_LOOK_S on, reaches one (Terrain.kill_hit, the volume grown by the craft's
        body) where the same path level does not: level (pitch 0). Both reach one: the nose 0.3 down. The map's roof
        (air_ceiling) leaves these out where a volume starts on a structure's top, the whole column over the roof out
        of bounds (Boneyard's soft kill boxes over its middle structures, 0.9-4.0 z over a 1.0 z roof): in tools/
        banshee_sim.py a run's way out, climbing to its start height, went up into them 144 times in 33 minutes of
        flying, and one Banshee in two died of the countdown."""
        T = s.T()
        if not hasattr(T, "kill_hit") or not T.has_kill_volumes():
            return
        v_up = me.vel.z if me.vel is not None else 0.0
        if v_up > 1.0:
            # (its own climb, whatever the nose says now: at 13 u/s boosted and 0.6 up it rose 7 u/s and went on 1.5 u
            # after a level nose, into Boneyard's blue base box; the way it is going, 0.3-0.9 s on: the nose down)
            hits = any(bool(T.kill_hit([me.pos.x + me.vel.x * t], [me.pos.y + me.vel.y * t], me.pos.z + v_up * t,
                                       safes=False)[0]) for t in (0.3, 0.6, 0.9))
            if hits:
                act.pitch = min(act.pitch, -0.4)
                s.air_unboost(act, sp.get("vtol"))
                s.climb_capped = getattr(s, "now", 0.0)
                s.note("air: climbing into a kill zone, nose down")
                return
        if act.pitch <= 0.05:
            return
        spd = max(me.vel.length(), 4.0)

        def reaches(pitch):
            cp, sn = math.cos(pitch), math.sin(pitch)
            fs = [k * spd for k in s.KILL_LOOK_S]
            xs = [me.pos.x + math.cos(act.yaw) * cp * f for f in fs]
            ys = [me.pos.y + math.sin(act.yaw) * cp * f for f in fs]
            # (the kill volumes only: the safe zone's top is the roof guard's, air_ceiling and its margins)
            return any(bool(T.kill_hit([x], [y], me.pos.z + sn * f, safes=False)[0]) for x, y, f in zip(xs, ys, fs))
        if not reaches(act.pitch):
            return
        act.pitch = 0.0 if not reaches(0.0) else -0.3
        if sp.get("vtol"):
            act.vertical = min(getattr(act, "vertical", 0.5), 0.5)
        s.climb_capped = getattr(s, "now", 0.0)                             # (air_pass's way out: as high as it goes)
        s.note("air: a kill zone over the climb, level")

    def odds_threats(s, now, me, snap, seen, only=None, all_aware=False):
        """(custom) The men who can shoot us now for brain/odds.py: in sight (aware: aiming at us, or the man who hit us
        in the last ODDS_FRESH s), and men known within ODDS_NEAR_R from a fresh belief (the team's, radar, a hit), who
        start ODDS_UNSEEN_LATE s later still. only: that man alone. all_aware: as if each were on us already (a chase
        round a corner, a hunt into a group). [(id, simulate() tuple)]."""
        att = getattr(s.per, "attacker_id", None)
        att_t = getattr(s.per, "attacker_t", -9.0)
        out = []
        for k, b in s.per.beliefs.items():
            if not isinstance(k, int) or (only is not None and k != only):
                continue
            e = snap.player(k)
            if e is None or not e.alive or e.team == me.team:
                continue
            in_sight = k in seen
            fresh = now - b.t < ODDS_FRESH and dist(me.pos, b.pos) < ODDS_NEAR_R
            if not (in_sight or fresh or only is not None):
                continue
            aware = all_aware or (k == att and now - att_t < ODDS_FRESH) or (in_sight and aims_at(e, me, 0.35))
            late = 0.0 if in_sight or all_aware else ODDS_UNSEEN_LATE
            riding = e.vehicle not in (None, -1)
            # (custom, Nov 18: Reach's guns, his difficulty's pace and its own: odds.REACH_GUNS, enemy_acc, own_pace)
            how = dict(game=s.game, acc=s.enemy_acc(e), mine=s.own_pace())
            ours, his, late_t = odds_model.threat(me, me.weapon, e, aware, snap.shieldless, riding, late, **how)
            for w in s.loaded_guns(me):
                # (custom, Nov 9: the best loaded gun it carries, the swap counted. Holding the Boltshot to give it up
                # for the owner's SAW (gun_to_drop), a Demon read itself unarmed at 17 u, odds 0.01-0.03, broke off
                # 1.3 u from the gun, swapped back, came again: twice, live Haven 20261109-181312)
                if w != me.weapon:
                    ours = min(ours, odds_model.threat(me, w, e, aware, snap.shieldless, riding, late, **how)[0]
                               + H4_SWAP_S)
            helpers = s.mate_kill_times(now, me, snap, e)
            if helpers:
                ours = odds_model.with_help(ours, helpers)    # (teammates with him in view: the kill is shared)
            out.append((k, (ours, his, late_t)))
        return out

    @staticmethod
    def loaded_guns(me):
        """(custom) The guns it carries with rounds in them or not known (ammo -1), in its inventory's order."""
        ammo = me.ammo or []
        return [w for i, w in enumerate(me.weapons or []) if w not in ("none", None) and (i >= len(ammo) or ammo[i] != 0)]

    @staticmethod
    def main_dry(me):
        """(custom) Every gun it carries but a sidearm (DEMON_SIDEARMS) is known empty, reserve and magazine, and it has
        such a gun: a BR at 0 with a loaded Boltshot."""
        ammo = me.ammo or []
        mains = [ammo[i] if i < len(ammo) else -1 for i, w in enumerate(me.weapons or [])
                 if w not in ("none", None) and w not in DEMON_SIDEARMS]
        return bool(mains) and all(a == 0 for a in mains)

    def power_grab(s, now, me, snap, scores, seen):
        """(custom, Nov 9) Halo 4 Demon: a power gun lying within POWER_GRAB_R (rank POWER_GRAB_RANK and up: the SAW,
        rockets, the sniper ...) that it does not carry loaded is its goal (POWER_GRAB_SCORE, over hunts and pushes),
        unless a man in sight is within POWER_GRAB_CLOSE or a Demon teammate on foot is nearer it by 2 u. The owner, Nov
        9: "why they take so long to pick up a power weapon after killing someone holding one. I died with the saw twice
        before they picked it up" (live Haven 20261109-181312: 7 s of a radar hunt, an objective and a one-shot hunt
        before the item scored, 1.2-1.9 against 3.0-3.4)."""
        if any(k in s.per.beliefs and dist(me.pos, s.per.beliefs[k].pos) < POWER_GRAB_CLOSE for k in seen):
            return
        key = ((s.map or {}).get("name"), me.team)
        demons = [snap.player(j) for j, v in TEAM_EYES.get(key, {}).items()
                  if j != me.id and v[2] == odds_model.DEMON_ACC and 0.0 <= now - v[0] <= TEAM_FRESH]
        demons = [p for p in demons if p is not None and p.alive and p.vehicle in (None, -1)]
        have = set(s.loaded_guns(me))
        skip = getattr(s, "rearm_skip", {})
        rest = s.swap_rested(me, snap)
        found = []
        for n, q in getattr(snap, "ground_weapons", None) or ():
            if (s.rank(n) < POWER_GRAB_RANK or n in have or skip.get((round(q.x), round(q.y)), 0.0) > now
                    or any(dist(q, p) < 2.5 for p in rest)):
                continue
            d = dist(me.pos, q)
            if d > POWER_GRAB_R or any(dist(p.pos, q) < d - 2.0 for p in demons):
                continue
            found.append((d, q, n))
        best = None
        bans = s.__dict__.setdefault("goal_ban", {})
        for d, q, n in sorted(found, key=lambda x: x[0]):
            # (Nov 9: a gun it gave up on as out of reach, headway's 30 s ban, while it stands beside it on its floor:
            # live Warhouse 20261109-184005, a Demon stuck on the walkway over the owner's SAW had it banned, then got
            # down 1.8-3 u from it and hunted on, the SAW struck from its scores each tick. A ban farther off holds,
            # and one the nav has no way to is passed over)
            key = s._goal_key(("item", q))
            if bans.get(key, 0.0) > now:
                if (q - me.pos).flat() <= POWER_UNBAN_R and abs(q.z - me.pos.z) < 1.0:
                    del bans[key]
                else:
                    continue
            try:
                ok = s.T().reaches(me.pos, q, jump=s.nav_jumps(), human=True)
            except Exception:
                ok = True
            if ok:
                best = (d, q, n)
                break
        if best is None:
            return
        _, q, n = best
        s.pickup_gun = (q, n)                            # (what lies there: gun_to_drop's slot to give up)
        scores[("item", q)] = max(scores.get(("item", q), 0.0), POWER_GRAB_SCORE)
        s.note(f"power weapon: the {n}, {best[0]:.1f} u")

    def mate_has_him(s, now, me, snap, e):
        """(custom) Halo 4 Demon: a teammate on foot fights e (TEAM_TARGETS, under TEAM_FRESH s old), kills him sooner
        than we would, and is winning that fight (his time on e under e's on him alone): e is his kill, not ours."""
        if e is None or not e.alive or not s.team_demon():
            return False
        key = ((s.map or {}).get("name"), me.team)
        eyes = TEAM_EYES.get(key, {})
        shieldless = getattr(snap, "shieldless", False)
        ours = odds_model.kill_time(me.weapon, dist(me.pos, e.pos), e, shieldless, s.game) / s.own_pace()
        for j, (t, k) in TEAM_TARGETS.get(key, {}).items():
            if j == me.id or k != e.id or not 0.0 <= now - t <= TEAM_FRESH:
                continue
            m = snap.player(j)
            if m is None or not m.alive or m.team != me.team or m.vehicle not in (None, -1):
                continue
            acc = eyes.get(j, (0.0, frozenset(), odds_model.ACC[False]))[2]
            d = dist(m.pos, e.pos)
            theirs = odds_model.kill_time(m.weapon, d, e, shieldless, s.game) / acc
            his = odds_model.kill_time(e.weapon, d, m, shieldless, s.game) / s.enemy_acc(e)
            # (his kill only when he is quicker by SPREAD_TIE, or about as quick with the lower id: two Demons alike on
            # one man each read him as the other's, both left and came back, live Haven 20261108-203750: target
            # switches within 3 s 13.6 a minute a Demon, 4.8 before, back to the same man within 2 s 5.9, 0.8 before)
            quicker = theirs < ours * (1.0 - SPREAD_TIE) or (theirs <= ours * (1.0 + SPREAD_TIE) and j < me.id)
            if quicker and theirs < his:
                return True
        return False

    def mate_kill_times(s, now, me, snap, e):
        """(custom) s each teammate with enemy e in his view (TEAM_EYES, under TEAM_FRESH s old) needs on e alone: his
        gun's time at his range over his accuracy. Teammates in vehicles, dead, or out of reach do not count."""
        book = TEAM_EYES.get(((s.map or {}).get("name"), me.team), {})
        out = []
        for j, (t, eyes, acc) in book.items():
            if j == me.id or e.id not in eyes or not 0.0 <= now - t <= TEAM_FRESH:
                continue
            m = snap.player(j)
            if m is None or not m.alive or m.team != me.team or m.vehicle not in (None, -1):
                continue
            kt = odds_model.kill_time(m.weapon, dist(m.pos, e.pos), e, snap.shieldless, s.game) / acc
            if math.isfinite(kt):
                out.append(kt)
        return out

    def fight_odds(s, now, me, snap, seen, only=None, all_aware=False):
        """(custom) Our odds in the fight in front of us (brain/odds.py simulate): over 1 we win, under 1 we lose."""
        th = s.odds_threats(now, me, snap, seen, only, all_aware)
        return odds_model.simulate([t for _, t in th]), th

    def chase_ok(s, now, me, snap, k):
        """(custom) Halo 4 Demon goes after a man out of its sight only with CHASE_MIN of its SHIELD (its body does not
        stand between it and a headshot: the owner, Nov 8; without shields, its body), winning against him alone round
        the corner (CHASE_ODDS, him aware), and with no other enemy known within CHASE_CLEAR_R of where he went. True
        for every other bot (their chase rules as before). (Nov 18: Reach Demon and Mythic too, team_demon.)"""
        if noble.skips(s.p, "chase", getattr(s, "game", None)) or not s.team_demon():   # (Nov 20: Noble's tune: chases as others do)
            return True
        b = s.per.beliefs.get(k)
        guard = me.health if snap.shieldless else odds_model.shield_left(me)
        if b is None or guard < CHASE_MIN:
            return False
        if any(isinstance(j, int) and j != k and now - c.t < 3.0 and dist(c.pos, b.pos) < CHASE_CLEAR_R
               and snap.player(j) is not None and snap.player(j).alive for j, c in s.per.beliefs.items()):
            return False
        o, _ = s.fight_odds(now, me, snap, [], only=k, all_aware=True)
        return o >= CHASE_ODDS

    def demon_odds_rules(s, now, me, snap, scores, seen):
        """(custom) Halo 4 Demon picks its fights by the odds (brain/odds.py; ODDS_* above), on foot, not carrying:
        - losing (under ODDS_BREAK, or under ODDS_BREAK + ODDS_HYST within ODDS_BREAK_HOLD s of the last break): to cover
          from them it can reach in ODDS_REACH_SHARE of the time it has left, over everything (ODDS_BREAK_SCORE), no
          hunt; with no such cover, it fights it out as before
        - a man in sight not aware of it it would not beat (under ODDS_ENGAGE): no fight with him; out of his sight to
          cover within ODDS_HIDE_R (ODDS_HIDE_SCORE)
        - a hunt toward two or more known enemies it would lose to all at once: dropped
        The owner, Nov 8: "they play recklessly they pursue losing fights, they challenge another player even when one
        shot". (Nov 18: Reach Demon and Mythic too, team_demon; the power grab stays Halo 4's.)"""
        if not s.team_demon() or me.vehicle not in (None, -1) or me.has_flag or snap.mode in ("race", "infection"):
            return
        if noble.skips(s.p, "odds", getattr(s, "game", None)):
            # (custom, Nov 20, the owner's Forge World report: "they should be killing me quicker") Noble with the odds
            # tuned off (brain/noble.py) breaks off nothing by them and drops no hunt: the team's trades and callouts only
            s.team_play(now, me, snap, scores, seen)
            return
        o, th = s.fight_odds(now, me, snap, seen)
        s.last_odds = round(o, 2)
        threats = [s.per.beliefs[k].pos for k, _ in th if k in s.per.beliefs]
        aware = [k for k, t in th if t[2] == 0.0 and k in seen]
        breaking = now - getattr(s, "odds_break_t", -9.0) < ODDS_BREAK_HOLD
        under = bool(th) and (o < ODDS_BREAK or (breaking and o < ODDS_BREAK + ODDS_HYST))
        if not under:
            s.odds_low_since = None
        elif getattr(s, "odds_low_since", None) is None:
            s.odds_low_since = now
        # (under the line ODDS_PERSIST s, or already breaking: a man stepping into view a moment is no reason to leave a
        # fight it is winning; replayed, a single low sample left 20% of its won fights)
        losing = under and (breaking or now - s.odds_low_since >= ODDS_PERSIST)
        slayer = snap.mode in TRADE_MODES                     # (custom, Nov 8: the trade rule, TRADE_MODES)
        close = min((dist(me.pos, s.per.beliefs[k].pos) for k in aware if k in s.per.beliefs), default=99.0)
        if losing and (aware or getattr(s.per, "attacker_id", None) in dict(th)):
            if slayer and s.trades([t for _, t in th]):
                s.note(f"odds {o:.2f}: losing, but a kill first: trade")
            elif close <= BREAK_CLOSE_R:
                # (custom, Nov 9: a man on it this close follows it to any cover: it fights it out. BREAK_CLOSE_R)
                s.note(f"odds {o:.2f}: he is on me at {close:.1f} u: fight it out")
            else:
                left = odds_model.time_left([t for _, t in th])    # (by its shield against precision guns)
                # (custom, Nov 8: of the cover it reaches in time, the one nearest a teammate: regroup_cover)
                cover = s.regroup_cover(me, threats, snap, ODDS_REACH_SHARE * left) if threats else None
                if cover is not None and dist(me.pos, cover) / ODDS_RUN < ODDS_REACH_SHARE * left:
                    for k in [k for k in scores if k[0] == "hunt"]:
                        del scores[k]
                    scores[("retreat", cover)] = max(scores.get(("retreat", cover), 0.0), ODDS_BREAK_SCORE)
                    s.odds_break_t = now
                    s.recharge_until = max(getattr(s, "recharge_until", 0.0), now + 5.0)
                    s.repeek_until = now + REPEEK_S             # (custom, Nov 8: re-peek with a full shield)
                    s.note(f"odds {o:.2f}: losing this one, break off")
                    return
        s.repeek_rule(now, me, snap, scores)
        # (custom, Nov 25, the owner: "Remove that entirely") three teams or more (FFA): no "not taking him on" and no
        # "a hunt into a group: dropped", the two odds rules that kept it from starting a fight (Sweeepin, live Launch
        # Station FFA: hunts dropped 1,368 times in a 5-minute match)
        ffa = len({p.team for p in snap.players if p.team != me.team}) >= 2
        for key in [k for k in scores if k[0] == "fight" and k[1] in seen]:
            k = key[1]
            e = snap.player(k)
            if e is None or k in aware or k == getattr(s.per, "attacker_id", None) and \
                    now - getattr(s.per, "attacker_t", -9.0) < ODDS_FRESH:
                continue
            if s.goal == ("fight", k) and now - getattr(s, "target_at", -9.0) > 0.0 and o >= ODDS_BREAK:
                continue                              # (in this fight already, not losing: finish it)
            if o < ODDS_ENGAGE and not (slayer and s.trades([t for _, t in th])) and not ffa:
                del scores[key]
                cover = s.cover_from(me, threats) if threats else None
                if cover is not None and dist(me.pos, cover) <= ODDS_HIDE_R:
                    scores[("retreat", cover)] = max(scores.get(("retreat", cover), 0.0), ODDS_HIDE_SCORE)
                s.note(f"odds {o:.2f}: not taking him on")
        for key in [k for k in scores if k[0] == "hunt" and isinstance(k[1], Vec)]:
            group = [j for j, b in s.per.beliefs.items() if isinstance(j, int) and now - b.t < 3.0
                     and dist(b.pos, key[1]) < CHASE_CLEAR_R and snap.player(j) is not None and snap.player(j).alive]
            if len(group) >= 2:
                there = dataclasses.replace(me, pos=key[1])     # (the fight is where the hunt goes)
                th2 = [t for j in group for _, t in s.odds_threats(now, there, snap, [], only=j, all_aware=True)]
                if odds_model.simulate(th2) < ODDS_BREAK and not (slayer and s.trades(th2)) and not ffa:
                    del scores[key]
                    s.note("a hunt into a group: dropped")
        s.team_play(now, me, snap, scores, seen)          # (custom, Nov 8: trades, callouts, third party)
        if s.h4_demon():
            s.power_grab(now, me, snap, scores, seen)     # (custom, Nov 9: a power gun lying close first; Halo 4's)

    def trades(s, threats):
        """(custom) The trade rule: it kills one of them before it drops (odds.kills_first) with its kill times x
        TRADE_MARGIN (the model's pace is its best)."""
        return odds_model.kills_first([(a * TRADE_MARGIN, b, c) for a, b, c in threats]) >= 1

    def repeek_rule(s, now, me, snap, scores):
        """(custom) Re-peek with a full shield (REPEEK_*): REPEEK_S s after a break-off, its shield under REPEEK_SHIELD,
        no hunt and no fight but with a man hurting it, one within REPEEK_CLOSE, one with his shield gone or one a
        teammate fights; it holds its cover. The owner: "Re-peek only with a full shield, never half-recharged"."""
        if now >= getattr(s, "repeek_until", 0.0) or snap.shieldless or me.shield >= REPEEK_SHIELD:
            return
        att, att_t = getattr(s.per, "attacker_id", None), getattr(s.per, "attacker_t", -9.0)
        key = ((s.map or {}).get("name"), me.team)
        mates_on = {k for j, (t, k) in TEAM_TARGETS.get(key, {}).items()
                    if j != me.id and k is not None and 0.0 <= now - t <= TEAM_FRESH}
        dropped = False
        for sk in [k for k in scores if k[0] in ("fight", "hunt")]:
            if sk[0] == "fight":
                k, e, b = sk[1], snap.player(sk[1]) if isinstance(sk[1], int) else None, s.per.beliefs.get(sk[1])
                if e is None or (k == att and now - att_t < ODDS_FRESH) or e.shield <= odds_model.ONE_SHOT \
                        or k in mates_on or (b is not None and dist(me.pos, b.pos) < REPEEK_CLOSE):
                    continue
            del scores[sk]
            dropped = True
        if s.goal[0] == "retreat":
            scores[s.goal] = max(scores.get(s.goal, 0.0), REPEEK_HOLD_SCORE)
        elif dropped:
            recent = [b.pos for k, b in s.per.beliefs.items() if isinstance(k, int) and now - b.t < 10.0]
            cover = s.cover_from(me, recent) if recent else None
            if cover is not None:
                scores[("retreat", cover)] = max(scores.get(("retreat", cover), 0.0), REPEEK_HOLD_SCORE)
        if dropped:
            s.note(f"shield {me.shield:.2f}: full first, no re-peek")

    def team_play(s, now, me, snap, scores, seen):
        """(custom) Halo 4 Demon, healthy (CHASE_MIN), after the odds rules: a teammate's killer pushed (TRADE_*), a man
        called one shot out of its sight hunted (CALLOUT_*), and a teammate's even or losing fight taken from an angle
        (THIRD_*); each only when it would kill him first (trades)."""
        guard = me.health if snap.shieldless else odds_model.shield_left(me)
        key = ((s.map or {}).get("name"), me.team)
        book = TEAM_ATTACKERS.get(key, {})
        prev = getattr(s, "_mates_alive", {})
        mates = {p.id: p for p in snap.players if p.team == me.team and p.id != me.id}
        for j, p in mates.items():
            was = prev.get(j)
            if was is not None and was[0] and not p.alive:
                a = book.get(j)
                if a is not None and a[0] is not None and now - a[1] <= TRADE_FRESH and dist(me.pos, was[1]) <= TRADE_R:
                    s.trade = (a[0], now + TRADE_S)
                    s.note(f"trade: #{j} is down, after #{a[0]}")
        s._mates_alive = {j: (p.alive, p.pos) for j, p in mates.items()}
        if guard < CHASE_MIN:
            return
        tr = getattr(s, "trade", None)
        if tr is not None and now < tr[1]:
            s.push_on(now, me, snap, scores, seen, tr[0], TRADE_SCORE, "trade")
        for k, (t, pos) in list(TEAM_CRACKED.get(key, {}).items()):
            if 0.0 <= now - t <= CALLOUT_S and k not in seen and dist(me.pos, pos) <= CALLOUT_R:
                s.push_on(now, me, snap, scores, seen, k, CALLOUT_SCORE, "one shot", pos)
        if seen:
            return                                     # (its own fight first: the third party is for a free Demon)
        eyes = TEAM_EYES.get(key, {})
        for j, (t, k) in TEAM_TARGETS.get(key, {}).items():
            m, e = snap.player(j), snap.player(k) if isinstance(k, int) else None
            b = s.per.beliefs.get(k)
            if (j == me.id or k is None or not 0.0 <= now - t <= TEAM_FRESH or m is None or not m.alive
                    or m.vehicle not in (None, -1) or e is None or not e.alive or b is None or now - b.t > 1.0
                    or dist(me.pos, b.pos) > THIRD_R):
                continue
            d = dist(m.pos, e.pos)
            theirs = odds_model.kill_time(m.weapon, d, e, snap.shieldless, s.game) / \
                eyes.get(j, (0, (), odds_model.ACC[False]))[2]
            his = odds_model.kill_time(e.weapon, d, m, snap.shieldless, s.game) / s.enemy_acc(e)
            if theirs < THIRD_EVEN * his:
                continue                               # (he is winning it: spread, not a third man)
            ux, uy = m.pos.x - b.pos.x, m.pos.y - b.pos.y
            n = math.hypot(ux, uy) or 1.0
            px, py = -uy / n, ux / n                    # (off the teammate's line, on our side of it)
            if px * (me.pos.x - b.pos.x) + py * (me.pos.y - b.pos.y) < 0:
                px, py = -px, -py
            r = min(THIRD_ANGLE_R, dist(me.pos, b.pos))
            # (he is busy with the teammate: judged not aware of us, odds_threats' late start)
            s.push_on(now, me, snap, scores, seen, k, THIRD_SCORE, "third party", b.pos + Vec(px * r, py * r, 0.0),
                      aware=False)

    def push_on(s, now, me, snap, scores, seen, k, score, why, point=None, aware=True):
        """(custom) team_play's push on enemy k: a fight if in sight, else a hunt to point (his place by default), when
        it would kill him first (trades; aware: round the corner he is on us, else his late start)."""
        e = snap.player(k) if isinstance(k, int) else None
        if e is None or not e.alive or e.team == me.team:
            return
        th = [t for _, t in s.odds_threats(now, me, snap, [], only=k, all_aware=aware)]
        if not th or not s.trades(th):
            return
        if k in seen:
            scores[("fight", k)] = max(scores.get(("fight", k), 0.0), score)
        else:
            b = s.per.beliefs.get(k)
            p = point if point is not None else (b.pos if b is not None and now - b.t <= 2.0 else None)
            if p is None:
                return
            scores[("hunt", p)] = max(scores.get(("hunt", p), 0.0), score)
        s.note(f"{why}: on #{k}")

    def nav_jumps(s):
        """Does its walk take the jumps people take along the way (the nav's jump routes, a jump onto a ledge)? Jump skill
        0.5 and up; (custom, Nov 8) Easy and Normal too (EASY_NAV_JUMP), their other jumps (hops, fight jumps, jump
        shots) by their jump skill as before."""
        return s.p.jump >= 0.5 or (EASY_NAV_JUMP and s.p.tier in ("novice", "average"))

    def h4_demon(s):
        """(custom) Fixed Demon in Halo 4: its Halo 4 only rules (the Boltshot swap, the melee range, the power grab).
        (Nov 18) Mythic too (profiles.demon_rules)."""
        return s.game == "h4" and profiles.demon_rules(s.p)

    def team_demon(s):
        """(custom) The fight odds (brain/odds.py), team play and the team's sightings: Halo 4 Demon, and (Nov 18, the
        owner) Reach Demon and Mythic; (Nov 18) Halo 4 Mythic too (profiles.demon_rules)."""
        return s.h4_demon() or (s.game == "reach" and profiles.demon_rules(s.p))

    def enemy_acc(s, e):
        """(custom, Nov 18) Man e's share of the odds' pace: in Reach a bot's by its difficulty (BOT_PROFILES), a person
        odds.ACC's; Halo 4 as before (odds.ACC person / bot)."""
        prof = BOT_PROFILES.get(((s.map or {}).get("name"), e.id)) if getattr(e, "is_bot", False) else None
        return odds_model.acc_of(e, prof, s.game)

    def own_pace(s):
        """(custom, Nov 18) Its own share of the odds' pace: Demon's DEMON_ACC, Mythic's own (odds.own_acc), in every
        game."""
        return odds_model.own_acc(s.p)

    def weak(s, e):
        """(custom, Nov 18) Reach: an enemy bot of a weak difficulty (under odds.DANGER_ACC: Normal and below, Blind,
        Tactician), known by its profile; never a person, nor a bot whose profile the team has not posted."""
        if s.game != "reach" or e is None or not getattr(e, "is_bot", False):
            return False
        prof = BOT_PROFILES.get(((s.map or {}).get("name"), e.id))
        return prof is not None and odds_model.acc_of(e, prof, s.game) < odds_model.DANGER_ACC

    def melee_r(s):
        """(custom, Nov 10) The floor distance a melee press goes from: H4_DEMON_MELEE_R for Halo 4 Demon, else MELEE_R."""
        return H4_DEMON_MELEE_R if s.h4_demon() else MELEE_R

    def retreat_juke(s, act):
        """The strafe juke on a retreat with a man in view, after the walk to cover (act: the walk in the view's frame).
        Upstream mixes the walk's strafe 0.6 with the juke's 0.4, which against a walk to the side cancels it to 0.2.
        (Custom, Nov 8) Halo 4 Demon: the juke RETREAT_JUKE across the walk, the walk kept at full speed. Live Haven
        20261108-182020: on 94 odds break-offs its walk to cover went 1.39 u/s, a (-0.36, -0.93) walk sent as
        (-0.36, -0.16); the 43 that died moved a median 1.2 u in their 1.65 s, the 51 that lived 3.2 u."""
        if not s.team_demon() or math.hypot(act.forward, act.strafe) < 0.1:
            act.strafe = act.strafe * 0.6 + s.strafe_dir * 0.4
            return
        n = math.hypot(act.forward, act.strafe)
        f, st, j = act.forward / n, act.strafe / n, RETREAT_JUKE * s.strafe_dir
        f, st = f - st * j, st + f * j              # (the walk plus the juke at right angles to it)
        m = math.hypot(f, st)
        act.forward, act.strafe = f / m, st / m

    def share_sightings(s, now, me, snap):
        """(custom) The team's sightings (TEAM_SIGHTINGS): post the enemies in our view; a Halo 4 Demon takes its
        teammates' fresh ones (under TEAM_FRESH s) as exact "team" beliefs where its own are older and not in view.
        The owner's choice, Nov 8: "Radar plus teammates' sightings" (no wallhack)."""
        key = ((s.map or {}).get("name"), me.team)
        book = TEAM_SIGHTINGS.setdefault(key, {})
        in_view = s.per.visible_enemies()
        for k in in_view:
            b = s.per.beliefs.get(k)
            if b is not None:
                book[k] = (now, b.pos, b.vel, me.id)
        acc = (odds_model.acc_of(me, s.p, "reach") if s.game == "reach"      # (custom, Nov 18: by its difficulty)
               else odds_model.own_acc(s.p) if profiles.demon_rules(s.p) else odds_model.ACC[False])
        TEAM_EYES.setdefault(key, {})[me.id] = (now, frozenset(k for k in in_view if isinstance(k, int)), acc)
        BOT_PROFILES[(key[0], me.id)] = s.p                # (custom, Nov 18: who it is, for the team's odds)
        facing = TEAM_FACING.setdefault(key, {})
        for k in in_view:
            e = snap.player(k) if isinstance(k, int) else None
            if e is not None and e.alive:
                facing[k] = (now, e.yaw, e.pos)
        g = getattr(s, "goal", None)
        TEAM_TARGETS.setdefault(key, {})[me.id] = (now, g[1] if g and g[0] == "fight" and isinstance(g[1], int) else None)
        # (custom, Nov 8: one-shot callouts and who is hurting us, TEAM_CRACKED / TEAM_ATTACKERS)
        cracked = TEAM_CRACKED.setdefault(key, {})
        for k in in_view:
            e = snap.player(k) if isinstance(k, int) else None
            if e is not None and e.alive and not snap.shieldless and e.shield <= odds_model.ONE_SHOT:
                cracked[k] = (now, e.pos)
        TEAM_ATTACKERS.setdefault(key, {})[me.id] = (getattr(s.per, "attacker_id", None),
                                                     getattr(s.per, "attacker_t", -9.0), me.pos)
        if not s.team_demon():
            return
        alive = {p.id for p in snap.players if p.alive and p.team != me.team}
        for k, (t, pos, vel, who) in list(book.items()):
            if k not in alive or now - t > TEAM_FRESH or now < t or who == me.id:
                if k not in alive or now - t > 10.0 or now < t:
                    book.pop(k, None)
                continue
            b = s.per.beliefs.get(k)
            if b is None or (not b.seen and b.t < t):
                s.per.beliefs[k] = Belief(pos, vel, t, False, "team")

    def piloting(s, me, snap):
        """(custom) At an aircraft's controls: in a vehicle that flies (vehicles.spec move "air"), in the driver's seat."""
        if me.vehicle in (None, -1) or getattr(s, "seat", "driver") != "driver":
            return False
        v = next((x for x in getattr(snap, "vehicles", ()) or () if x.get("handle") == me.vehicle), None)
        return bool(v) and (vehicles.spec(v["kind"]) or {}).get("move") == "air"

    def air_ceiling(s, x, y, T):
        """(custom) The highest an aircraft's middle goes at (x, y): the map's roof (Terrain.air_roof) less AIR_ROOF_M,
        and no higher than he flew any aircraft here (vehicles.AIR_ENVELOPE ceiling); +inf where neither says
        (air_roof_guard's limit, shared with air_pass's run heights). (custom, Nov 18) A soft roof's margin is
        AIR_ROOF_SOFT_M (roof_margin)."""
        roof = getattr(T, "air_roof", None)
        lim = roof(x, y) - s.roof_margin(T, x, y)[0] if roof is not None else math.inf
        env = vehicles.envelope(s.map.get("name")) if s.map else None
        if env is not None:
            lim = min(lim, env["ceiling"])   # (the highest he flew any aircraft here, his flag)
        return lim

    def base_map(s):
        """(custom, Nov 19) The built-in map this match is on: a Forge layout's ("<map>/variants/<v>") its base's name."""
        return ((s.map or {}).get("name") or "").split("/")[0]

    def roof_margin(s, T, x, y):
        """(custom, Nov 18) (margin, no-climb band) under the map's roof at (x, y): in Reach a soft roof's (Terrain.
        air_roof_soft, a countdown over it) AIR_ROOF_SOFT_M and AIR_ROOF_SOFT_BAND, else AIR_ROOF_M and AIR_ROOF_BAND."""
        soft = getattr(T, "air_roof_soft", None) if s.game == "reach" else None
        if soft is not None and soft(x, y):
            return AIR_ROOF_SOFT_M, AIR_ROOF_SOFT_BAND
        return AIR_ROOF_M, AIR_ROOF_BAND

    def air_snap_bomb(s, now, me, act, snap):
        """(custom, Nov 19) Reach: a Banshee's bomb ready (rod_next) goes on any enemy on foot under the nose, after
        every guard has steered it, whatever the run is doing (its way out and its turn back too): REACH_BOMB_R off,
        the nose within BOMB_GUN_R of his feet, a clear line (line_clear). The cycle press goes out this tick (fuel_rod
        did its tick already), the shot REACH_FUELROD's rhythm after. air_pass's bomb waited for a run's own man in its
        window; in tools/banshee_sim.py's Boneyard drills a ride spent half its time on the way out of a run (guns
        off, no bomb) and an enemy was in the open within 18 u on 17% of its ticks; the owner's bomb kills came from
        3.8-17.3 u, and his bomb-first spam was one every 3.1 s."""
        if s.game != "reach" or getattr(s, "seat", "driver") != "driver":
            return
        mv = s.air_vel(now, me)          # (custom, Dec 1: every tick, its places kept for the speed, air_vel)
        s.air_view_note(now, act)        # (custom, Dec 1: and its view, for the steady look, bomb_release)
        if (getattr(s, "rod", None) is not None or now < getattr(s, "rod_next", 0.0)
                or not getattr(s, "can_cycle", True)):
            return
        v = next((x for x in snap.vehicles if x["handle"] == me.vehicle), None)
        if v is None or vehicles.kind_of(v["kind"]) != "banshee" or now < getattr(s, "exit_until", 0.0):
            return
        lo, hi = REACH_BOMB_R
        o = eye(me)
        for e in snap.players:
            # (custom, Nov 25: a man in a vehicle too, the owner: "Make the bot shoot at things it sees")
            if e.team == me.team or not e.alive or e.id == me.id:
                continue
            d = dist(me.pos, e.pos)
            # (custom, Nov 25) selected AIR_BOMB_LEAD_S of its closing speed early, so its shot (0.25 s after the
            # press) comes inside the bomb's reach, not 3-4 u further in
            to = e.pos - me.pos
            closing = max(0.0, (mv.x * to.x + mv.y * to.y + mv.z * to.z) / max(d, 1e-6))
            if not lo <= d <= hi + min(AIR_BOMB_LEAD_MAX, closing * AIR_BOMB_LEAD_S) \
                    or not s.line_clear(now, me, e.id, snap):
                continue
            ya, pa = angles_to(o, s.bomb_lead(o, e.pos, game_vel(e)))     # (Nov 26: where he will be when it lands)
            r = math.atan2(BOMB_GUN_R, max(d, 1.0))
            if abs(wrap(ya - act.yaw)) < r and abs(pa - act.pitch) < r:
                sel = getattr(s, "bomb_sel", None) if s.bomb_kept() else None
                if sel is not None:
                    # (custom, Nov 25) kept selected, its shot is now: inside AIR_BOMBER_DROP_R and with the craft's own
                    # nose on him (the bomb leaves along it, air_pass). Live Spire 20261125-193322: all 15 bombs went at
                    # 17-19 u, the tick he came into reach; 3 of the 4 let go under 9 u/s killed, none of the 9 at
                    # 12-27 u/s (the view on his feet within 0.3 u on most)
                    # (tried the same day and taken out: held to AIR_BOMBER_DROP_R, 11 u, with the craft's nose on him.
                    # Replayed over that match, 2 of its 62 dives had the view on a man inside 11 u, 15 inside 18 u:
                    # its dives pass 12-24 u over their man, air_pass)
                    if d > hi:
                        continue
                    # (custom, Nov 25) its release: the craft's nose on him too, from 15 u in while closing, never
                    # boosted or past AIR_REL_MAX_SPD (bomb_release)
                    if not s.bomb_release(now, me, v, e, d, ya, pa, r, act):
                        continue
                s.rod_next = now + fuelrod_times(s.game)[0]
                if sel is not None and now - sel >= fuelrod_times(s.game)[1]:
                    # (custom, Nov 25) the bomb kept selected (fuel_rod): its shot this tick
                    s.rod = ["shot", now]
                    act.cycle, act.fire, act.fire2 = False, True, False
                    s.note("air: him under the nose, the bomb away")
                    return
                s.rod = ["to", now - 1e-3]
                act.cycle = sel is None
                if s.bomb_kept() and sel is None:
                    s.bomb_sel = now
                act.fire, act.fire2 = False, False
                s.note("air: him under the nose, the bomb")
                return

    def air_snap_fire(s, now, me, act, snap):
        """(custom) An aircraft's pilot fires whenever its nose, after every guard has steered it, is on an enemy inside
        CANNON_R: within AIR_GUN_R of his middle, as air_pass's run aims (fire_gate still wants the clear line). A
        player taps the cannons on anyone who crosses his nose, on the way out and round a wall too. Live Blood Crash
        20261108-024522: the wall guards turned the nose on 337 of the 461 in-range run rows, which fired 10% of the
        time to the 47% of the others; the way out never fired; two Demon pilots fired 7 shots in 10 s and died."""
        if act.fire or getattr(s, "seat", "driver") != "driver" or getattr(s, "rod", None) is not None:
            return
        v = next((x for x in snap.vehicles if x["handle"] == me.vehicle), None)
        sp = vehicles.spec(v["kind"]) if v else None
        if not sp or sp["move"] != "air" or now < getattr(s, "exit_until", 0.0):
            return
        o = eye(me)
        for e in snap.players:
            if e.team == me.team or not e.alive or e.id == me.id:
                continue
            d = dist(me.pos, e.pos)
            if d > CANNON_R or not s.line_clear(now, me, e.id, snap):
                continue
            ya, pa = angles_to(o, e.pos + Vec(0, 0, CROUCH_CHEST if crouched(e) else CHEST))
            r = math.atan2(AIR_GUN_R, max(d, 1.0))
            if abs(wrap(ya - act.yaw)) < r and abs(pa - act.pitch) < r:
                act.fire = True
                s.note("air: on him, snap shot")
                return

    LINE_FRESH = 0.0         # s: only this tick's line counts (Perception looks at every enemy in view every tick)

    def line_clear(s, now, me, tid, snap, head=None):
        """A clear line from our eye to enemy tid now: Perception's (Terrain.los over the level and its placed objects)
        within LINE_FRESH s, and no vehicle across it (the level data has none: a Warthog parked between takes the
        rounds). No shot without one."""
        if now - s.per.clear_at.get(tid, -9.0) > s.LINE_FRESH:
            return False
        e = snap.player(tid) if isinstance(tid, int) else None
        if e is None:
            return True
        selected = getattr(s, "shot_part", None)
        if head is None and selected is not None and selected[0] == tid:
            head = selected[1]
        h4 = head is not None and h4_demon_fire(s.p, s.game, me, e)
        direct_fire = h4 or (head is not None and reach_demon_direct_fire(s.p, s.game, me, e))
        ray = live_head_ray(me, e) if head else None
        if h4:
            ray = h4_ray(me, e, head)       # (Halo 4 Demon: the real view to the part, the chest too)
        elif direct_fire and head and e.head_pos is not None:
            ray = head_solution(me, e)
        # sight passes windows and fences, a round only fences and glass that breaks (Terrain.sees / shot_los,
        # maps/<map>/wall_kinds.json): a man seen behind bullet-proof glass gets no shot (s.glassed: since when). Only a
        # window between: where the level data has a solid wall too, Perception's line stands (the man shooting us, a
        # test's world), as before the wall kinds
        glassed = s.__dict__.setdefault("glassed", {})
        T = s.T() if s.map is not None else None
        if not direct_fire:
            if (ray is None and getattr(T, "see_clear", None) is not None
                    and T.sees(me.pos, e.pos) and not T.shot_los(me.pos, e.pos)):
                glassed.setdefault(tid, now)
                return False
            glassed.pop(tid, None)
        # Reach Demon's selected part has its own shot ray below, including material and vehicle checks.
        if head is None:
            a = me.pos + Vec(0, 0, EYE)
            b = e.pos + Vec(0, 0, CROUCH_CHEST if crouched(e) else CHEST)
        else:
            parts = getattr(s.per, "target_parts", {}).get(tid)
            if parts is None or not parts[int(head)]:
                return False
            if ray is not None and getattr(T, "point_los", None) is not None:
                if not T.point_los(*ray, mode="shot"):
                    return False
                if h4 and not rider_hull_clear(snap, e, ray):
                    return False                     # (a rider's vehicle between: its body takes the round)
            elif getattr(T, "target_parts", None) is not None:
                shot_parts = T.target_parts(me.pos, e.pos, eye(me).z - me.pos.z,
                                            aim_height(False, crouched(e)), aim_height(True, crouched(e)), mode="shot")
                if not shot_parts[int(head)]:
                    return False
            a, b = ray if ray is not None else (eye(me), e.pos + Vec(0, 0, aim_height(head, crouched(e))))
        ab = b - a
        L2 = ab.x * ab.x + ab.y * ab.y + ab.z * ab.z
        if L2 < 4.0:
            return True                                       # (within 2 u nothing fits between)
        for v in getattr(snap, "vehicles", ()) or ():
            if v.get("handle") in (me.vehicle, e.vehicle):
                continue
            c = vpos(v) + Vec(0, 0, 0.4)
            ac = c - a
            u = (ac.x * ab.x + ac.y * ab.y + ac.z * ab.z) / L2
            if 0.05 < u < 0.95:
                q = c - (a + ab * u)
                if q.x * q.x + q.y * q.y + q.z * q.z < 0.81:   # (within 0.9 u of its middle)
                    return False
        return True

    def noble_flicker(s, now, k):
        """(custom, Nov 22, the owner: "I was never out of its sight line once") Noble keeps its fight on a man it saw
        within NOBLE_FLICKER_S, or who hit it within it: a line that flickers off a moment (a lip, a pillar's edge, the
        map's model of them) is no reason to walk off. Live Asylum 20261122-195647 at 14.16 and 15.24 s: CactusMailbox's
        sight of the owner dropped a tick and its fight went with it, to a patrol and its objective, while he shot it."""
        if not profiles.fixed_noble(s.p) or not isinstance(k, int):
            return False
        if now - s.per.last_seen.get(k, -99.0) <= NOBLE_FLICKER_S:
            return True
        return (getattr(s.per, "attacker_id", None) == k
                and now - getattr(s.per, "attacker_t", -99.0) <= NOBLE_FLICKER_S)

    def on_sight_fire(s, now, me, act, snap):
        """(custom, Nov 22, the owner: "when an enemy peaks I want the bot to instantly shoot them at whatever body part
        they see no matter what. The bots are supposed to be good yet they dont shoot on site") Legendary, Blind,
        Tactician, Mythic, Demon and Noble: no press this tick, and the view the game has now (me.yaw / me.pitch, where a
        round goes) passes within ON_SIGHT_R of an enemy in its own eyes, in reach, a line from its eye to that part of
        him: pressed, at its gun's pace, whatever it plans (a hunt, a walk, another man it means to finish). Live Asylum
        20261122-190403 at 73.0-74.1 s: a Mythic held its aim on the owner's friend at 13.6 u for 1.1 s without a press,
        its target a man one shot from dead it had no shot at, and lost the fight that followed. The shot's part is what
        it sees of him (the head, else the chest, else where the view is); a charge, splash, blade or empty gun, a
        sprint, a held armor lock, a throw or a melee: no."""
        if (act.fire or not (profiles.fixed_high(s.p) or profiles.fixed_mythic(s.p)) or not me.alive
                or me.vehicle not in (None, -1) or me.has_flag or act.grenade or act.melee or act.ability
                or me.weapon in CHARGE or me.weapon in SPLASH or me.weapon in LUNGE or me.weapon in ("none", "unknown")
                or getattr(s, "fired_last", False) or now < getattr(s, "next_fire", 0.0)
                or (me.equipment == "sprint" and me.ability_on) or s.dry(me)):
            return
        i = me.weapons.index(me.weapon) if me.weapon in me.weapons else -1
        if 0 <= i < len(me.mag) and me.mag[i] == 0:
            return
        o = eye(me)
        cp = math.cos(me.pitch)
        ray = Vec(math.cos(me.yaw) * cp, math.sin(me.yaw) * cp, math.sin(me.pitch))
        T = s.T()
        best = None
        att = getattr(s.per, "attacker_id", None)
        shooter = att if now - getattr(s.per, "attacker_t", -9.0) < ON_SIGHT_HIT_S else None
        for k in set(s.per.visible_enemies()) | ({shooter} if shooter is not None else set()):
            e = snap.player(k)
            if e is None or not e.alive or e.team == me.team:
                continue
            # (the man hurting it now is looked at too, but his line is checked as any other's. Trusting his hits blind
            # sent a Noble's two rounds into a platform's edge under the owner, live Asylum 20261122-195647 at 251.7 and
            # 252.2 s; the false blocks it worked round were a piece's wall bins over its real top, Terrain._ray)
            trust = False
            d = dist(me.pos, e.pos)
            if d > reach(me.weapon, s.game):
                continue
            top = e.head_pos if e.head_pos is not None else e.pos + Vec(0.0, 0.0, 0.45 if e.crouching else 0.62)
            for f in (1.0, 0.85, 0.7, 0.55, 0.4, 0.25):              # head down to the legs
                p = e.pos + (top - e.pos) * f
                v = p - o
                t = v.x * ray.x + v.y * ray.y + v.z * ray.z
                if t <= 0.3:
                    continue
                off = (v - ray * t).length()
                if off > ON_SIGHT_R:
                    continue
                if not trust:
                    try:
                        if not T.los(o, p):
                            continue
                    except Exception:
                        continue
                if best is None or off < best[0]:
                    best = (off, k, d, trust)
                break
        if best is None:
            return
        _, k, d, trust = best
        if profiles.fixed_noble(s.p) and getattr(s.aim, "noble_on", None) != k:
            # (custom, Nov 22, later) Noble: only with its own lock on him (Aim.noble_lock). Its off-lock presses here hit
            # 3 of 26, live Asylum 20261122-195647; its own trigger already fires the tick the lock takes him
            return
        chest, head = (getattr(s.per, "target_parts", {}).get(k) or (False, False))[:2]
        if chest or head:
            s.shot_part = (k, bool(head))          # (the snap, Demon's and Noble's, onto what it sees of him)
        elif getattr(s, "shot_part", None) is not None and s.shot_part[0] != k:
            s.shot_part = None                     # (no part of him the checks see: the round goes where the view is)
        s.on_sight = (now, k, trust)
        act.fire = s.shot_now = True
        s.next_fire = now + s.fire_gap(me.weapon, d, snap.player(k), snap.shieldless)
        s.note(f"on sight: #{k} in the crosshair, fire")

    def fire_gate(s, now, me, act, snap):
        """The last word on the trigger, whoever pressed it (a hand gun, a seat's gun, a vehicle's): an enemy in front of
        the aim with a clear line to him (line_clear), or no shot. A charge being held stays held (letting go fires it);
        grenades are not shots (a man behind cover gets one: the flush in fight)."""
        if not act.fire:
            return
        if me.weapon in CHARGE and getattr(s, "charge_since", None) is not None and me.vehicle == -1:
            return
        sight = getattr(s, "on_sight", None)
        if sight is not None and sight[0] == now:
            # (custom, Nov 22) on_sight_fire's press: the man in the crosshair, his line checked as any other's (the man
            # hurting it now: his rounds prove it, on_sight_fire)
            if sight[2] or s.line_clear(now, me, sight[1], snap):
                return
            act.fire = s.shot_now = False
            s.note("no clear line: hold fire")
            return
        selected = getattr(s, "shot_part", None)
        npt = getattr(s, "noble_point", None)
        if npt is not None and npt[1] == now and selected is not None and selected[0] == npt[0]:
            return          # (custom, Nov 22) Noble's shot at the part of him that shows: its line checked in fight
        target = snap.player(selected[0]) if selected is not None else None
        h4 = h4_demon_fire(s.p, s.game, me, target)
        direct_fire = h4 or reach_demon_direct_fire(s.p, s.game, me, target)
        for e in (target,) if direct_fire else snap.players:
            if e.team == me.team or not e.alive or e.id == me.id:
                continue
            d = dist(me.pos, e.pos)
            off = abs(wrap(math.atan2(e.pos.y - me.pos.y, e.pos.x - me.pos.x) - act.yaw))
            # A Demon DMR command snaps to its checked point after the view turn cap (Halo 4 Demon: every gun, think).
            aligned = (direct_fire and (me.weapon == "dmr" or h4)) or d < 2.0 or off < max(0.15, math.atan2(1.2, d))
            if (not aligned and target is not None and e.id == target.id and selected[1]
                    and demon_precision_snap(s.p, s.game, me) and profiles.protected_aim(s.p)):
                aligned = True     # (H2/H2A/H3 Demon's precision guns: the press snaps to his head after this, think)
            if aligned and s.line_clear(now, me, e.id, snap):
                return
        act.fire = s.shot_now = False
        s.note("no clear line: hold fire")

    def prenade_ok(s):
        """(custom, Nov 13, the owner: "make only legendary blind and demons use the pre nade mechanic") fixed Legendary
        (Blind with it, tier top) and Demon; not Tactician, not Scaling, not the lower tiers."""
        return PRENADE and profiles.fixed_high(s.p) and not profiles.fixed_tactician(s.p) and s.grenades_allowed()

    def prenade_later(s, now, *a):
        """(custom, Nov 22) A pre-nade's doorway search cut off by the route cap (optional_search): again next think."""
        s.prenade_next = now
        return False

    @optional_search(prenade_later)
    def prenade(s, now, dt, me, snap, act):
        """(custom, Nov 13) A pre-nade, the owner's own play in a 1v1: a grenade at the doorway a man is about to come
        through, thrown before either can see the other, then the angle held. The opener (a grenade once he is in view)
        lost them gunfights: 0.6 s not shooting while he shoots. This one costs no gunfight.
        1. An enemy it cannot see, known within PRENADE_FRESH s (eyes, radar, a hit, a callout), PRENADE_MIN-PRENADE_MAX
           u off, moving its way (his heading within 70 degrees of the line to it).
        2. His doorway: the walkable way from where he is (Demon: anticipate.predict, where he got to; the others his
           last place on along his heading) to it; the first point of that way it has a line to.
        3. The timing: his time to the doorway at a run (anticipate.RUN_SPEED) within PRENADE_ETA s (the grenade's
           flight and fuse); earlier he waits it out, later he is through.
        4. The throw: the view on the doorway's floor (PRENADE_LOFT: the arc, 0 for now: thrown along the view), the
           button held PRENADE_PRESS s, then the angle held PRENADE_HOLD s standing, the gun up.
        5. Never with a man in view (that is the opener), a teammate by the doorway (nade_clear), the doorway within
           PRENADE_MIN of itself, its flag, a vehicle; once per man per PRENADE_PER_MAN s, the grenade cooldown after.
        True while it is turning, throwing or holding (the view and the feet are its)."""
        if not s.prenade_ok():
            return False
        st = getattr(s, "prenade_st", None)
        if st is not None:
            peek, until, phase, k = st
            if now > until or (phase != "throw" and s.per.visible_enemies()) or me.vehicle not in (None, -1):
                s.prenade_st = None
                return False
            aim_at = peek + Vec(0.0, 0.0, PRENADE_LOFT * dist(me.pos, peek))
            act.yaw, act.pitch = s.aim.step(now, dt, me, None, aim_at, Vec(), False)
            want_y, want_p = angles_to(eye(me), aim_at)
            if phase == "turn":
                if abs(wrap(want_y - me.yaw)) < PRENADE_ALIGN and abs(want_p - me.pitch) < PRENADE_ALIGN:
                    s.prenade_st = (peek, now + PRENADE_PRESS, "throw", k)
                    s.grenade_ready_at = now + PRENADE_COOLDOWN
                    act.grenade = True
                    s.note("pre-nade: thrown at the doorway")
                else:
                    s.note("pre-nade: turning to the doorway")
            elif phase == "throw":
                act.grenade = True
                act.forward = act.strafe = 0.0
                if now + dt >= until:
                    s.prenade_st = (peek, now + PRENADE_HOLD, "hold", k)
            else:
                act.forward = act.strafe = 0.0
                act.sprint = False
                # (custom, Nov 22, the owner: "holding a door wait they can strafe a little ... Anything other than
                # standing completely still in the open") a small side to side on the spot, the doorway in view
                s.hold_shuffle(now, me, act)
                s.note("pre-nade: holding the doorway")
            s.att = ["prenade", k, round(peek.x, 1), round(peek.y, 1)]
            return True
        if (me.vehicle not in (None, -1) or me.has_flag or now < s.grenade_ready_at or s.per.visible_enemies()
                or now < getattr(s, "prenade_next", 0.0)):
            return False
        s.prenade_next = now + PRENADE_EVERY              # (a way search each look: not every tick)
        T = s.T()
        last = s.__dict__.setdefault("prenade_last", {})
        best = None
        from . import anticipate
        for k, b in s.per.beliefs.items():
            e = snap.player(k) if isinstance(k, int) else None
            if (e is None or not e.alive or e.team == me.team or b.seen or now - b.t > PRENADE_FRESH
                    or b.source not in ("eyes", "radar", "hit", "callout") or now - last.get(k, -99.0) < PRENADE_PER_MAN):
                continue
            d = dist(me.pos, b.pos)
            if not PRENADE_MIN <= d <= PRENADE_MAX + 6.0:
                continue
            to = me.pos - b.pos
            v = b.vel
            if v.flat() < 0.5 or (v.x * to.x + v.y * to.y) < math.cos(math.radians(70)) * v.flat() * to.flat():
                continue                                    # not coming this way
            if profiles.demon_rules(s.p):
                where = anticipate.predict(T, me.pos, b, now, tracker=True)
            else:
                where = b.pos + Vec(v.x, v.y, 0.0) * min(1.0, now - b.t)
            try:
                way = T.path_ahead(where, me.pos, n=int(d * 1.6 / 0.25) + 8, limit=d * 1.6 + 6.0)
            except Exception:
                continue
            walked, prev, peek = 0.0, where, None
            for q in way:
                walked += dist(prev, q)
                prev = q
                if T.los(me.pos, q):
                    peek = q
                    break
            if peek is None:
                continue
            dp = dist(me.pos, peek)
            eta = walked / anticipate.RUN_SPEED
            if not (PRENADE_MIN <= dp <= PRENADE_MAX and PRENADE_ETA[0] <= eta <= PRENADE_ETA[1]):
                continue
            if not s.nade_clear(me, peek, snap):
                continue
            if best is None or eta < best[0]:
                best = (eta, k, peek)
        if best is None:
            return False
        eta, k, peek = best
        last[k] = now
        s.prenade_st = (peek, now + PRENADE_TURN, "turn", k)
        s.note(f"pre-nade: #{k} due at the doorway in {eta:.1f} s")
        return s.prenade(now, dt, me, snap, act)

    BOXED_S, BOXED_R = 12.0, 2.0   # s walking without leaving 1.2 u of a spot, walls on every side within BOXED_R u

    def boxed_in(s, now, me, act):
        """Walls on every side within BOXED_R (the 'crosshair distance' in 16 directions) and BOXED_S s walking without
        leaving 1.2 u of one spot: a sealed pocket, no way out on foot. A person throws a grenade at his feet (the
        respawn is the way out); again every 4 s while he lives. Live Boneyard 20261105-044042: the game respawned two
        defenders INSIDE a closed 2.2 x 2.5 u crate at (254.7, 88.4, -4.0) (the BSP's walls all round, its lid 2 u up),
        217 s and 22 s there, never out alive (round end). True when it threw."""
        if me.vehicle != -1:
            return False
        if now < getattr(s, "box_hold", 0.0):           # the throw under way: the button held, the view where it went
            act.forward = act.strafe = 0.0
            act.yaw, act.pitch, act.grenade = s.box_aim[0], s.box_aim[1], True
            return True
        if getattr(s, "box_pos", None) is None or dist(me.pos, s.box_pos) > 1.2:
            s.box_pos, s.box_since = me.pos, now
            return False
        if now - s.box_since < s.BOXED_S or now < getattr(s, "box_nade_t", -9.0) + 4.0:
            return False
        T = getattr(s, "_terrain", None)
        if T is None:
            from .maps import terrain
            T = s._terrain = terrain(s.map)
        cl = [(T.clearance(me.pos, k * math.pi / 8, far=3.0), k * math.pi / 8) for k in range(16)]
        if max(c for c, _ in cl) >= s.BOXED_R:
            s.box_since = now                  # open somewhere: stuck, not sealed (the wiggle's job); look again later
            return False
        # each try another throw, held 0.3 s: at the feet, at the nearest wall level (it bounces back), up at the lid.
        # Live B20 (Spartan 2 respawned into the crate at 124.1 s, there 190+ s): 21 one-tick presses aimed at the floor
        # (sent as pitch -1.13), not one frag went off (shield 1.0 all along, carnage: 0 suicides)
        k = getattr(s, "box_tries", 0)
        s.box_tries = k + 1
        wall = min(cl)[1]
        s.box_aim = ((act.yaw, -1.45), (wall, 0.0), (act.yaw, 0.9))[k % 3]
        s.box_hold, s.box_nade_t = now + 0.3, now
        act.forward = act.strafe = 0.0
        act.yaw, act.pitch, act.grenade = s.box_aim[0], s.box_aim[1], True
        s.note(("boxed in: a grenade at my feet", "boxed in: a grenade off the wall", "boxed in: a grenade at the lid")[k % 3])
        return True

    def unstuck(s, now, me, act, snap=None):
        """If we keep trying to move but go nowhere, wiggle out in a random direction (with a
        jump) for a moment. Every shipped bot needs this; a stuck bot reads as a bot. Stuck with
        nobody near: something solid the level data lacks is ahead; paths learn to go around."""
        moving = abs(act.forward) + abs(act.strafe) > 0.3
        # (a lift ride stands still in its column on purpose; a zone shuffle keeps within 0.9 u of the middle, inside the
        # 0.6 u-for-1.2-s test below: it wiggled an Easy holder 1.4 u out of Boneyard's box, test_fluidity_fixes 8d)
        if not moving or getattr(s, "lift_ride", None) or s.on_cannon(now) or now < getattr(s, "shuffle_until", 0.0):
            s.stuck_since, s.stuck_pos = None, None
            return
        if now < getattr(s, "final_step_until", 0.0) and getattr(s, "grab_point", None) is not None:
            s.stuck_since, s.stuck_pos = None, None          # onto an objective: move_to hops at it itself (random
            return                                           # wiggles turned the bots off Spire's core stand)
        if s.boxed_in(now, me, act):
            return
        s.redirect(now, me, act)
        if getattr(s, "backoff_until", 0.0) > now:      # a man standing in us: step back off him
            rel = s.backoff_dir - act.yaw
            act.forward, act.strafe = math.cos(rel), math.sin(rel)
            return
        if getattr(s, "wiggle_until", 0) > now:
            if getattr(s, "wiggle_dir", None) is not None:   # wedged: out the way it came (world angle)
                rel = s.wiggle_dir - act.yaw
                act.forward, act.strafe = math.cos(rel), math.sin(rel)
            else:
                act.forward, act.strafe = s.wiggle
            # getting unstuck is navigation: every tier jumps
            act.jump = now < getattr(s, "wiggle_jump_until", 0.0) or s.rng.random() < 0.05
            s.note(f"unstuck wiggle (try {getattr(s, 'wedge_n', 1)} at this spot)")
            return
        if getattr(s, "stuck_pos", None) is None or dist(me.pos, s.stuck_pos) > 0.6:
            s.stuck_pos, s.stuck_since = me.pos, now
            s.free_pos = me.pos                # it moved: here it was free
            s.fight_bumps = 0
        elif s.goal[0] == "fight" and now - s.stuck_since > 0.6 and getattr(s, "fight_bumps", 0) < 4:
            # blocked mid-fight (a wall, a railing, a man standing in us): a player strafes the other way
            # or steps back off the man; the random wiggle is for being wedged (the player's Reach game:
            # 282 of 388 stuck episodes on scenery were mid-fight, 109 more were body blocks)
            s.fight_bumps = getattr(s, "fight_bumps", 0) + 1
            # (with a sword or hammer only a teammate: the enemy against us is the man to hit, not to step back from; a
            # sword run pushing into him backed off 0.5 s, issue #3: pushed back by a bubble)
            blocker = min((p for p in (snap.players if snap else []) if p.id != me.id and p.alive
                           and (p.team == me.team or me.weapon not in LUNGE)
                           and dist(p.pos, me.pos) < 1.3), key=lambda p: dist(p.pos, me.pos), default=None)
            if blocker is not None:
                s.backoff_dir = math.atan2(me.pos.y - blocker.pos.y, me.pos.x - blocker.pos.x)
                s.backoff_until = now + 0.5
                s.note("body block: step back")
            else:
                s.strafe_dir, s.next_strafe_flip = -s.strafe_dir, now + 0.5
                act.strafe = -act.strafe
                s.note("blocked in a fight: strafe the other way")
            s.stuck_pos, s.stuck_since = me.pos, now
        elif now - s.stuck_since > 1.2:
            # nobody in the way: only a man ahead explains it (teammates bunched beside or behind it, all stuck at
            # the same unmapped crate, kept it from ever learning the spot: Boneyard Invasion, live)
            move = act.yaw + math.atan2(act.strafe, act.forward)
            ahead_of = lambda r, cone: snap is not None and any(
                p.id != me.id and p.alive and dist(p.pos, me.pos) < r
                and abs(wrap(math.atan2(p.pos.y - me.pos.y, p.pos.x - me.pos.x) - move)) < cone for p in snap.players)
            # ... unless wedged at the spot for its fourth try with no body right in front: four red attackers wedged
            # together at Boneyard's 251, 56.5 for 100+ s, none learned it (Invasion round 2, live)
            wedged = getattr(s, "wedge_n", 0) >= 4 and not ahead_of(0.9, 0.6)
            alone = not ahead_of(1.6, 1.2) or wedged
            if alone and not s.planned_jump and (s.LEARN_IN_FIGHT or s.goal[0] != "fight"):   # strafe in place: no wall
                if getattr(s, "_terrain", None) is None:
                    from .maps import terrain
                    s._terrain = terrain(s.map)
                ahead = me.pos + Vec(math.cos(move), math.sin(move), 0) * 0.5
                wp = getattr(s, "wp", None)
                if wp is not None and wp.z < s.feet(me).z - 0.5 and (wp - me.pos).flat() < 1.5:
                    # stuck stepping down to the nav's next point: the landing is the spot (its cost on the level we
                    # stand on left the drop as cheap as before: Sidewinder's flag rooms, live, 25+ stalls at (25.6,
                    # -30.6, -0.8) and its mirror over a drop through a beam onto a 0.25 u strip at -2.4 no person
                    # walked, four spots learned at -0.8 round it and the nav still through it)
                    ahead = Vec(wp.x, wp.y, wp.z)
                if s._terrain.ground_ok(ahead.x, ahead.y, ahead.z):   # a void ahead: the edge guard's stop
                    s._terrain.learn_stuck(ahead, who=s.id)
                if wedged and s.wedge_n == 4:
                    # a lip across the way: the spot and one each side, for sure (one small disk at a time, the
                    # path squeezed past it onto the same lip: three spots there already, Boneyard)
                    px, py = -math.sin(move), math.cos(move)
                    for k in (0.0, 0.55, -0.55):
                        q = ahead + Vec(px * k, py * k, 0)
                        if s._terrain.ground_ok(q.x, q.y, q.z):
                            s._terrain.learn_stuck(q, sure=True)
            a = s.rng.uniform(0, 2 * math.pi)
            s.wiggle = (math.cos(a), math.sin(a))
            s.wiggle_until = now + s.rng.uniform(0.5, 1.0)
            # still in the same spot after a wiggle: wedged in scenery the level data lacks (a Lockdown bot
            # jump-shot onto an unmapped ledge and stood 334 s; 15-33 s wedges in most games). Each further
            # try starts with a held jump, every other one back toward where it last moved freely (the way
            # in), from the third try at the spot (two is common and harmless)
            wp = getattr(s, "wedge_pos", None)
            s.wedge_pos, s.wedge_n = (wp, s.wedge_n + 1) if wp is not None and dist(me.pos, wp) < 0.6 else (me.pos, 1)
            free = getattr(s, "free_pos", None)
            s.wiggle_dir, s.wiggle_jump_until = None, 0.0
            if s.wedge_n == 2 or (s.wedge_n > 2 and s.wedge_n % 4 == 0):
                # a lip the level data lacks: jump on along the way (live, Boneyard's Elite spawn nook: the way out at
                # 251, 56.5 needs a jump; random wiggles took 170 s, its spawn was its only "free" spot)
                s.wiggle_jump_until = now + 0.45
                s.wiggle_dir = move + s.rng.uniform(-0.25, 0.25)
            elif s.wedge_n >= 3:
                s.wiggle_jump_until = now + 0.35
                if s.wedge_n % 2 == 1 and free is not None and (free - me.pos).flat() > 0.3:
                    s.wiggle_dir = math.atan2(free.y - me.pos.y, free.x - me.pos.x) + s.rng.uniform(-0.4, 0.4)
            s.stuck_pos, s.stuck_since = me.pos, now

    def edge_guard(s, now, me, act):
        """Never walk, strafe, juke, wiggle or jump off a deadly edge (Halo 2's Lockout and
        Ascension: open edges over the void). On the ground: if the floor ~1 unit along the move
        (2 units for a jump) is a fall to death, stand still and do not jump. In the air (a
        jump shot, a knock): steer back over the last solid ground. Planned gap jumps pass."""
        if getattr(s, "_terrain", None) is None:
            from .maps import terrain
            s._terrain = terrain(s.map)
        T = s._terrain
        if getattr(s, "lift_ride", None):
            return                     # a gravity lift's column has no floor to read: the lift is the floor (ride_lift)
        if s.on_cannon(now):
            return                     # a man cannon's throw (ride_cannon): its window would steer at the landing off the pad
        if s.kit.flying(now):
            return                     # a jetpack flight up to a goal (Kit.fly_to checked the air): "air steer back" pulled
                                       # it back under the ledge it flies onto
        # (the jump window before the final steps' early return: move_to marks a person's take-off as final steps on the
        # tick it jumps, so the window was never set and "air steer back" took over 0.3 s after the nav stopped offering
        # the jump; live Spire game 10)
        if getattr(s, "planned_jump", False):
            # a long drop is a long fall: fly on to the landing all the way down (live Spire: the guard steered the
            # core carriers back under the 37 u drop's take-off onto the ledge there, and the fall killed all of them;
            # people's way runs on 3.5 u and slides down the spire's side). Gravity about 4 u/s^2
            land = getattr(s, "jump_land", None)
            drop = max(0.0, me.pos.z - land.z) if land is not None else 0.0
            s.jump_until = now + 1.2 + math.sqrt(2.0 * drop / 4.0)
        land = getattr(s, "jump_land", None)
        if (now < getattr(s, "jump_until", 0.0) and not getattr(s, "planned_jump", False) and land is not None
                and abs(me.pos.z - land.z) < 0.35 and (me.pos - land).flat() < 1.0
                and T.ground_ok(me.pos.x, me.pos.y, me.pos.z, drop=0.6 + me.pos.z - s.feet(me).z)):
            # landed: on the floor at the landing and the nav offers no jump now. The window held on 1.2 s past the end
            # of a person's walked route (every step of it a planned jump) and steered the bot back to the route's last
            # point as it walked on: live Boneyard B11-B14, the Elites' way up the plank to the -6 walkway at
            # (249.2, 90.6), the stick back and forth every 0.3 s (logs/tmp/invasion_regress/replay_think.py)
            s.jump_until = 0.0
        if now < getattr(s, "jump_until", 0.0):
            over = not T.ground_ok(me.pos.x, me.pos.y, me.pos.z, drop=4.0)
            # committed: on for the landing over the gap and over floor on the way (a slope it touches first); move_to,
            # still offered the jump, would steer back to the take-off. Over the void with a long way down: onto it, not
            # past it (fall_steer)
            land = getattr(s, "jump_land", None)
            if land is not None and over and me.pos.z - land.z > 3.0:
                s.fall_steer(me, land, act)
            elif land is not None and (over or (me.pos - land).flat() > 0.3):
                s.steer(me, land, act, True, arrive=0.05)
            if over:
                act.jump = False                                    # whatever the new goal wants
            return
        if now < getattr(s, "final_step_until", 0.0):
            return                     # the last steps (or a hop) onto an objective whose floor the nav lost (Spire's
                                       # core: 1491 "edge stop"s 2.7 u from it, live)
        # H2A reports the position 0.38 above the floor (tools/ground_offset.py; the others 0): with
        # drop 0.6 bots on solid floor read airborne and strafed off Lockout's edges in fights
        grounded = T.ground_ok(me.pos.x, me.pos.y, me.pos.z, drop=0.6 + me.pos.z - s.feet(me).z)
        # not falling for 0.4 s is floor, in the level data or not (Boneyard, live: two bots stood 418 s and 81 s at z
        # -5.25 off their spawn platform's edge, "air steer back" every tick pushing them at the last mapped ground and
        # cancelling every jump the unstuck wiggle asked for)
        rest = getattr(s, "_eg_rest", None)
        if rest is None or (me.pos - rest[1]).flat() > 0.1 or abs(me.pos.z - rest[1].z) > 0.03:
            s._eg_rest = rest = (now, me.pos)
        grounded = grounded or now - rest[0] > 0.4
        lg = getattr(s, "last_ground", None)
        if lg is not None and me.pos.z < lg.z - 5 and not getattr(s, "fall_learned", False):   # Lockout kills ~6 down
            d = me.pos - lg                # fell off where the level data has floor: learn the edge
            if d.flat() > 0.05:
                T.learn_stuck(lg + Vec(d.x, d.y, 0) * (0.4 / d.flat()), who=s.id)
            s.fall_learned = True
        if grounded:
            s.last_ground, s.fall_learned = me.pos, False
        elif lg is not None and me.pos.z < lg.z - 1.0 and not T.ground_ok(me.pos.x, me.pos.y, lg.z, drop=3.5):
            # a metre under the ledge over a deadly drop there is no way back up onto it: onto a soft landing it can
            # still reach (Spire's heat vents), as a planned drop (live Spire: the core carrier slid off the rim 1.7 u
            # past the vent drop's take-off, braked and steered back at the rim in the air, and fell 36 u to its death
            # with the vent 6.9 u off)
            land = s.soft_landing(T, me)
            if land is not None:
                s.jump_land, s.jump_until = land, now + 1.0 + s.fall_time(me, land)
                s.fall_steer(me, land, act)
                s.note("air: onto the landing below")
                act.jump = False
                return
        moving = abs(act.forward) + abs(act.strafe) >= 0.1
        c, sn = math.cos(act.yaw), math.sin(act.yaw)
        mx, my = c * act.forward - sn * act.strafe, sn * act.forward + c * act.strafe   # strafe + = left
        n = math.hypot(mx, my) or 1.0
        reach = (0.6, 1.1, 1.8) if act.jump else (0.6, 1.1)
        wp = getattr(s, "wp", None)
        to = (wp - me.pos) if wp is not None else None
        # the drop to it from the feet: H2A's body height made flat floor a step down, and the guard below skipped on
        # 20,044 of ~33,000 walking ticks (Zenith CTF)
        drop = s.feet(me).z - wp.z if wp is not None else 0.0
        if (wp is not None and not act.jump and moving and MAX_RISE < drop <= MAX_DROP + 0.3
                and to.flat() < 2.0 and T.ground_ok(wp.x, wp.y, wp.z + 0.3, drop=0.6)
                and (to.flat() < 0.15 or (mx * to.x + my * to.y) / (n * to.flat()) > 0.82)):
            # (moving at it: the command may be slowed by the turn-first rule, which made the guard use its long probes:
            # live, the bot faced 79-109 degrees with its next point at -151) the nav's own step down onto the floor
            # below (a drop it planned, up to MAX_DROP): the probe ahead and the momentum brake overshoot a narrow ledge
            # and read the floor under it as the void. Breakneck King of the Hill: 52% of 4,900 edge stops on two
            # walkway edges over the hill, 2.4 u above a ledge the path drops to; hill holders sat 20 u from it (median)
            # and the hill stood empty 65% of the match
            s.edge_since = None
            s.note("step down")
            return
        if not act.jump and getattr(s, "nav_cmd", None) == (act.forward, act.strafe):
            reach = (0.3,)    # following the path (walkable floor only): a long probe overshoots
                              # the next corner of a narrow walkway into the void and froze bots
        safe = not moving or all(T.ground_ok(me.pos.x + mx / n * k, me.pos.y + my / n * k, me.pos.z) for k in reach)
        # momentum: the probes look along the command, but a bot runs ~2.3 u/s and a strafe jump drifts on
        # after the command stops (14 of 93 Lockout deaths were falls in fights). Where it will be
        # shortly, if that is over a deadly drop: push against the motion, no jump. Man cannons and
        # vehicles (fast) are left alone; on the path a short horizon (corners of narrow walkways)
        last, s._eg_last = getattr(s, "_eg_last", None), (now, me.pos)
        ref_z = s.last_ground.z if getattr(s, "last_ground", None) is not None else me.pos.z
        v, sp = Vec(0, 0, 0), 0.0
        if last is not None and 0 < now - last[0] < 0.5:
            v = (me.pos - last[1]) * (1.0 / (now - last[0]))
            sp = v.flat()
        # (not against the motion its own brake made the tick before: on a ledge with a drop each side the brake's push
        # read as momentum over the other drop, braked back, and so on every tick, the stick never the nav's again:
        # sim Sidewinder CTF seed 3, a bot 41.6 s at the red flag room's (29.5, -31.9), 0.07 u to and fro; the probes
        # along the command below still stop a step over the edge)
        bk = getattr(s, "brake_last", None)
        own = bk is not None and last is not None and bk[0] == last[0] and v.x * bk[1] + v.y * bk[2] > 0.0
        if sp > 0 and now - getattr(s, "runup_t", -9.0) > 0.3 and not own:
            horizon = 0.15 if getattr(s, "nav_cmd", None) == (act.forward, act.strafe) else 0.4
            if 0.8 < sp < 5.0 and not T.ground_ok(me.pos.x + v.x * horizon, me.pos.y + v.y * horizon, ref_z, drop=3.5):
                bx, by = -v.x / sp, -v.y / sp
                act.forward, act.strafe, act.jump = c * bx + sn * by, -sn * bx + c * by, False
                s.note("edge brake")
                s.brake_last = (now, bx, by)
                return
        if safe:
            s.edge_since = None
        if grounded:
            if not safe and s.edge_other_way(T, me, act, reach):
                s.edge_since = None
                s.note("edge: the other way")
            elif not safe:
                act.forward, act.strafe, act.jump = 0.0, 0.0, False
                s.note("edge stop")
                # held at an edge: a person turns away and goes another way, he does not stand there until his plan
                # changes ("edge stop" was the first reason bots stood still: 8-12% of their standing live, up to 44%
                # in Cyberdyne sims). After 0.6 s the spot it walked to (a loiter step, a detour) is dropped and it
                # decides again
                s.edge_since = getattr(s, "edge_since", None) or now
                if now - s.edge_since > 0.6:
                    s.loiter_pt = s.detour_pt = None
                    s.next_decide, s.edge_since = now, None
            elif act.jump and not moving and not T.ground_ok(me.pos.x, me.pos.y, me.pos.z, drop=4.0):
                act.jump = False
            elif act.jump:             # a jump shot or a juke (planned jumps returned above): it lands up to
                # ~2.4 on along the command and the motion; floor there within 1.5 down, or no jump (a "floor"
                # 4 down was Lockout's narrow lower ledges, missed; 8 of 89 deaths were such falls)
                dirs = ([(mx / n, my / n)] if moving else []) + ([(v.x / sp, v.y / sp)] if sp > 0.8 else [])
                far = (0.6, 1.2, 1.8) if now - rest[0] > 0.4 else (0.6, 1.2, 1.8, 2.4)   # (a hop from standing)
                if not all(T.ground_ok(me.pos.x + ux * k, me.pos.y + uy * k, me.pos.z, drop=1.5)
                           for ux, uy in dirs for k in far):
                    act.jump = False
                    s.note("jump cancelled: landing over a drop")
            return
        back = getattr(s, "last_ground", None)
        # floor within 3.5 (MAX_DROP, the nav's ledge drops, + 0.5) below where it left the ground, not where it is:
        # falling, the window slid down onto a far lower floor and the bot stopped steering back (Lockout)
        over_void = not T.ground_ok(me.pos.x, me.pos.y, back.z if back is not None else me.pos.z, drop=3.5)
        if back is not None and (over_void or not safe):
            s.steer(me, back, act, True, arrive=0.05)      # air control: back over solid ground
            s.note("air steer back")
            act.jump = False

    def edge_other_way(s, T, me, act, reach):
        """A move the probes stop at an edge: the same move with the strafe the other way, the strafe alone the other way,
        the forward alone, the strafe alone, whichever first keeps floor under every probe (the guard's own: no step off
        a real ledge). A person at a ledge side-steps the other way, he does not freeze in a fight. Live Ascension:
        "edge stop" was 60% of the bots' standing fight ticks, and at every one of the 3,973 some way was safe (the
        strafe either way at 59%, toward the man at 74%: logs/tmp/edge_alt.py). Fights and pull-backs only, no jump."""
        if act.jump or s.goal[0] not in ("fight", "retreat"):
            return False                              # (a walk keeps its path's own stop and re-plan)
        f, st = act.forward, act.strafe
        c, sn = math.cos(act.yaw), math.sin(act.yaw)
        for nf, ns in ((f, -st), (0.0, -st), (f, 0.0), (0.0, st)):
            if abs(nf) + abs(ns) < 0.1:
                continue
            mx, my = c * nf - sn * ns, sn * nf + c * ns
            n = math.hypot(mx, my) or 1.0
            if all(T.ground_ok(me.pos.x + mx / n * k, me.pos.y + my / n * k, me.pos.z) for k in reach):
                act.forward, act.strafe = nf, ns
                if ns and ns * st < 0 and s.goal[0] == "fight":
                    s.strafe_dir = -s.strafe_dir          # the juke goes on the safe way
                return True
        return False

    @staticmethod
    def fall_time(me, land):
        """Seconds until a faller comes down to land's height (live velocity: me.vel.z; the sim's is 0)."""
        h, vd = max(0.0, me.pos.z - land.z), -me.vel.z         # (vd: its speed down)
        return (-vd + math.sqrt(max(0.0, vd * vd + 2.0 * GRAVITY * h))) / GRAVITY

    def fall_steer(s, me, land, act):
        """Falling onto a landing: steer from where it would come down coasting (its speed over the time left to fall to
        the landing's height) onto it; within 0.3 u it lets the stick go. A full stick at the landing put a jumper over
        Spire's heat vent 20 u up at 2.4 u/s, and he came down 2.3 u past it: 22 of 29 deaths off the top in three live
        matches (-30) came down 1.7-2.6 u off a vent. a skilled player's drop: 1.4-1.8 u/s all the way down, 0.2 u from
        the vent."""
        t = s.fall_time(me, land)
        miss = Vec(land.x - me.pos.x - me.vel.x * t, land.y - me.pos.y - me.vel.y * t, 0.0)
        if miss.flat() < 0.3:
            act.forward = act.strafe = 0.0
        else:
            s.steer(me, me.pos + miss, act, True, arrive=0.0)

    def soft_landing(s, T, me):
        """The nearest soft landing (a drop people showed onto something that breaks the fall: Spire's heat vents,
        maps/<map>/drops.json) over 2 u below it that a faller may reach: at a run's 2.4 u/s in the time left to fall
        there, plus a vent's 1 u; None. (Under its ledge a faller has no way back: a try for one is never worse.)"""
        best = None
        for _, _, k, _ in getattr(T, "hjumps", ()):
            if not k.get("soft"):
                continue
            land = Vec(*k["land"][:3])
            d = (land - me.pos).flat()
            if me.pos.z - land.z > 2.0 and d <= 2.4 * s.fall_time(me, land) + 1.0 and (best is None or d < best[0]):
                best = (d, land)
        return best[1] if best else None

    def segment_ok(s, me, w):
        """Floor all along the straight walk to waypoint w (every 0.3 units)?"""
        if getattr(s, "_terrain", None) is None:
            from .maps import terrain
            s._terrain = terrain(s.map)
        d = w - me.pos
        n = d.flat()
        return all(s._terrain.ground_ok(me.pos.x + d.x * k / n, me.pos.y + d.y * k / n, me.pos.z)
                   for k in [x * 0.3 for x in range(1, int(n / 0.3) + 1)])

    def crouch_spots(s, me, act):
        """Floor people walked crouched (LiDAR): every tier crouches on it and just before it.
        That is navigation (a low gap, a vent), not a fighting trick."""
        if getattr(s, "_terrain", None) is None:
            from .maps import terrain
            s._terrain = terrain(s.map)
        cells = getattr(s._terrain, "crouch_cells", None)
        if not cells:
            return
        from .terrain import crouch_key
        c, sn = math.cos(act.yaw), math.sin(act.yaw)
        ax, ay = me.pos.x + (c * act.forward - sn * act.strafe) * 0.5, me.pos.y + (sn * act.forward + c * act.strafe) * 0.5
        if crouch_key(me.pos.x, me.pos.y, me.pos.z) in cells or crouch_key(ax, ay, me.pos.z) in cells:
            act.crouch = True

    def lift_near(s, x, y, r=2.0):
        """A gravity lift's base within r units of (x, y) (the map's "lift" features), or None."""
        for f in s.map.get("features", []):
            if f.get("kind") == "lift" and math.hypot(f["pos"][0] - x, f["pos"][1] - y) < r:
                return Vec(*f["pos"])
        return None

    def lift_detour(s, me, point):
        """(custom, Nov 18) The lift chance (LIFT_P): on a trip up, the way by a gravity lift's ride when it is little
        longer than the nav's; on any trip, by a man cannon's throw (a ride link flagged launch: the owner's drawn ones,
        a Forge cannon's, maps.forge_throws). The take-off to walk to while it holds (s.via_lift), True when the ride
        began here (s.lift_ride: ride_lift, or s.cannon_ride: ride_cannon), or None: the nav's own way."""
        if me.vehicle != -1:
            s.via_lift = None
            return None
        now = getattr(s, "now", 0.0)
        via = getattr(s, "via_lift", None)
        if via is not None:
            take, base, land, goal, until, air = via
            # (custom, Nov 28) a lift chosen is kept through a short fight (LIFT_KEEP_S: fighting, falling back,
            # hunting a man), its clock stopped meanwhile, and taken again after it with no new roll. The owner's
            # Highlands report 20261128-194320, "they barely go up. Even though there is a gravity lift": in 11 of 13
            # attackers' lift trips traced a fight, retreat, hunt or boarding came within about 5 s, the choice was
            # dropped, and after it the 60% roll came again (10 s to the next one on that goal when it failed)
            off = (point - goal).flat() > LIFT_GOAL_R or abs(point.z - goal.z) > 2.0
            away = getattr(s, "via_lift_away", None)
            if off and s.goal[0] in LIFT_KEEP_GOALS:
                if away is None:
                    s.via_lift_away = now
                elif now - away > LIFT_KEEP_S:
                    s.via_lift = s.via_lift_away = None
                return None                          # (for now, the nav's way to where the fight takes it)
            gap = now - (away if away is not None else getattr(s, "via_lift_seen", now))
            if not off and gap > 0.5:                # back from it (a fight's moves may not walk here at all)
                if gap > LIFT_KEEP_S or (me.pos - take).flat() > LIFT_REACH:
                    via, s.via_lift = None, None     # (too long, or far off now: a respawn at home)
                else:
                    until += gap
                    s.via_lift = via = (take, base, land, goal, until, air)
            s.via_lift_away, s.via_lift_seen = None, now
        if via is not None:
            if now > until or (point - goal).flat() > LIFT_GOAL_R or abs(point.z - goal.z) > 2.0:
                s.via_lift = None                    # (too slow, or the goal moved on: the nav's way)
            elif (me.pos - take).flat() < 0.9 and abs(me.pos.z - take.z) < 1.0:
                s.via_lift = None
                if air is not None:                  # a cannon: onto its pad, thrown to the landing
                    s.cannon_ride = (Vec(take.x, take.y, me.pos.z), land, now, air, None)
                    s.note("lift chance: on the man cannon")
                    return True
                s.lift_ride = (base, land, now)
                s.lift_from = (me.pos.z, (round(take.x, 1), round(take.y, 1)))   # (ride_lift: stalled, dead)
                s.note("lift chance: up the lift")
                return True
            else:
                return take
        roll = getattr(s, "lift_roll", None)
        if roll is not None and now < roll[1] and (point - roll[0]).flat() < LIFT_GOAL_R:
            return None
        T = s.T()
        hj = getattr(T, "hjumps", None)
        if not isinstance(hj, list) or not hj:
            return None
        up = point.z - me.pos.z >= LIFT_UP
        if not up:                                   # (a trip not up: only a cannon's throw, if the map has one)
            hl = getattr(s, "_has_launch", None)
            if hl is None or hl[0] is not hj:
                hl = s._has_launch = (hj, any(k.get("launch") for _, _, k, _ in hj))
            if not hl[1]:
                return None
        s.lift_roll = (point, now + LIFT_ROLL_S)
        if s.rng.random() >= LIFT_P:
            return None
        try:
            here = T._node(me.pos)
            to_goal = T._field(point, human=True)
            direct = float(to_goal[here])
        except Exception:                            # (a place off the numbers: the nav's way)
            return None
        if not math.isfinite(direct) or direct < LIFT_MIN_TRIP:
            return None
        fails, best = getattr(s, "jump_fails", {}), None
        for _, dst, k, w in T.hjumps:
            to, la = k.get("take_off"), k.get("land")
            if not (k.get("ride") and to and la):
                continue
            air = float(k.get("flight_s") or k.get("air_s") or 2.0) if k.get("launch") else None   # (cannon_of)
            base = None if air is not None else s.lift_near(to[0], to[1])
            if air is None and (base is None or not up or la[2] - to[2] < LIFT_UP):
                continue                             # (no lift by it, or no trip up)
            f = fails.get((round(to[0], 1), round(to[1], 1)))
            if f is not None and f[0] >= 2 and now < f[1]:
                continue                             # (one this bot found dead or short: ride_lift, ride_cannon)
            after = float(to_goal[dst])
            if not math.isfinite(after) or after >= direct:
                continue                             # (it lands no nearer the goal)
            walk = float(T._field(Vec(*to[:3]), human=True)[here])
            if not math.isfinite(walk) or walk > LIFT_REACH:
                continue
            cost = walk + w + after
            if cost - direct <= min(LIFT_DETOUR, LIFT_DETOUR_SHARE * direct) and (best is None or cost < best[0]):
                best = (cost, walk, Vec(*to[:3]), base, Vec(*la[:3]), air)
        if best is None:
            return None
        cost, walk, take, base, land, air = best
        s.via_lift = (take, base, land, point, now + walk / 2.0 + 6.0, air)
        s.note(f"lift chance: to the {'man cannon' if air is not None else 'lift'} ({cost - direct:.1f} longer)")
        return take

    def lift_base(s, j, me):
        """The column a jump j (from nav) rides up: a gravity lift's base by its take-off (lift_near), or a launcher's
        whose people's link climbs steeply (10+ u up, 1.5+ times its flat way): Spire's lifts under the spire are filed
        as inv_mancannon launchers; run as a jump at the landing 15 u aside, its riders left the column at once. None:
        no lift."""
        up = j.z - me.pos.z
        if up <= 3.0:
            return None
        base = s.lift_near(j.sx, j.sy)
        if base is not None or up < 10.0 or up < 1.5 * math.hypot(j.x - j.sx, j.y - j.sy):
            return base
        for f in s.map.get("features", []):
            if f.get("kind") == "launcher" and math.hypot(f["pos"][0] - j.sx, f["pos"][1] - j.sy) < 2.0:
                return Vec(*f["pos"])
        return None

    def cannon_of(s, j):
        """The airtime (s) of an owner-drawn man cannon ride whose take-off and landing a jump j (from nav) is
        (maps.owner_ride_links: flagged launch), or None: another jump."""
        C = getattr(s, "_cannons", None)
        if C is None:
            C = s._cannons = [(k["take_off"], k["land"], float(k.get("flight_s") or k.get("air_s") or 2.0))
                              for _, _, k, _ in getattr(s.T(), "hjumps", ()) if k.get("launch")]
        for to, ld, t in C:
            if math.hypot(to[0] - j.sx, to[1] - j.sy) < 0.05 and math.hypot(ld[0] - j.x, ld[1] - j.y) < 0.05:
                return t
        return None

    def on_cannon(s, now):
        """Whether a man cannon ride (ride_cannon) is under way: begun no more than its airtime and 8 s ago (one left by
        a death or a fight keeps nothing off longer)."""
        r = getattr(s, "cannon_ride", None)
        return r is not None and now - r[2] < r[3] + 8.0

    def ride_cannon(s, me, act):
        """On a man cannon ride the owner drew (s.cannon_ride: pad, landing, start, airtime, when it reached the pad):
        onto the pad and on across it toward the landing (no jump: the cannon throws whoever steps on it), then for
        the landing all the flight. Run as a jump it was judged short 1.5 s on, in the air for 2.2-2.4 (the owner's
        rides of Adrift's), and the edge guard steered it back. False when the ride is over: landed, or never thrown
        (4 s at the pad, or off it), or too long (the airtime and 2 s): that take-off is left 60 s (jump_blocked)."""
        pad, land, t0, air, on = s.cannon_ride
        now = getattr(s, "now", 0.0)
        key = (round(pad.x, 1), round(pad.y, 1))
        if not s.on_cannon(now):
            s.cannon_ride = None                 # left long ago (a death, a fight): no verdict on the cannon
            return False
        if (me.pos - land).flat() < 1.5 and abs(me.pos.z - land.z) < 0.8:
            s.cannon_ride = None
            s.note("man cannon: landed")
            return False
        if on is None and (me.pos - pad).flat() < 0.5:
            on = now
            s.cannon_ride = (pad, land, t0, air, on)
        thrown = on is not None and (me.pos - pad).flat() > 2.0
        if ((on is None and (now - t0 > 6.0 or (me.pos - pad).flat() > 6.0))
                or (on is not None and not thrown and now - on > 4.0) or (thrown and now - on > air + 2.0)):
            s.cannon_ride = None
            fails = s.__dict__.setdefault("jump_fails", {})
            fails[key] = (fails.get(key, (0, 0.0))[0] + (2 if not thrown else 1), now + 60.0)
            s.note("man cannon: short of its landing" if thrown else "man cannon: not thrown")
            return False
        s.steer(me, land if on is not None else pad, act, True, arrive=0.05)
        act.jump = False
        s.planned_jump, s.jump_land = True, land
        s.nav_cmd = (act.forward, act.strafe)
        return True

    def way_in(s, me, point):
        """Into an Elephant's bay for a goal in it (Sandtrap: each team's flag hangs there and is captured on its floor,
        vehicles.ELEPHANT). The level's nav has no vehicle in it: bots pushed against the hull (about 1,000 unstuck
        wiggles beside one flag) and a carrier stood under his stand 80 s. (where to head, straight): round the hull to
        the rear ramp's foot by the nav, then straight up the ramp and along the bay floor. None: no Elephant's bay in
        it. (upstream 0.3.0, build 20261112-1632) The deck (Sandtrap's capture spot, vehicles.ELEPHANT flag_return) up the
        stairs from the bay floor, the ways in from outside (elephant_entry), round the hull for a goal past it
        (round_hull). Also (where to head, straight, True): a jump there. (custom, Nov 24) Halo 3 only (ELEPHANT_GAMES);
        his deck jump off (DECK_JUMP: ours has no crouch-jump), the stairs instead."""
        if getattr(s, "game", None) not in ELEPHANT_GAMES:
            return None
        E = vehicles.ELEPHANT
        for v in getattr(s, "vehicles_now", ()):
            fr = vehicles.frame_of(v) if vehicles.kind_of(v["kind"]) == "elephant" else None
            if fr is None:
                continue
            local, world = fr
            gf, gl, gz = local(point)
            f0, f1, w = E["bay"]
            if not (f0 <= gf <= f1 and abs(gl) <= w and 0.2 < gz < 2.6):
                # a goal past it: the level's nav has no Elephant in it, and bots ran into its side. Within 6 u of it on
                # the sand, the next 10 u of the way cutting through the hull: round its nearest corner
                bf, bl, bz = local(me.pos)
                h0, h1, hw = E["hull"]
                if bz < 0.4 and h0 - 6.0 < bf < h1 + 6.0 and abs(bl) < hw + 6.0:
                    n = math.hypot(gf - bf, gl - bl)
                    k = min(1.0, 10.0 / max(n, 1e-6))
                    c = s.round_hull((bf, bl), (bf + (gf - bf) * k, bl + (gl - bl) * k))
                    if c is not None:
                        return world(*c), False
                continue
            bf, bl, bz = local(me.pos)
            (af, al), (tf, tl) = E["ramp"]
            well = s.well_step(world, (bf, bl, bz))
            if well is not None:          # (first: the front left well's top lies inside the bay's box, over the deck's z)
                return well
            if f0 - 0.3 <= bf <= f1 + 0.3 and abs(bl) <= w + 0.3 and 0.35 < bz < 2.6:
                # inside (not on its roof): a goal on the second floor from the bay floor is up its stairs, from their
                # foot at the rear (a player's flags, vehicles.ELEPHANT); on the deck or for a goal down here, along
                (sf, sl), (uf, ul, uz) = E["stair"]
                # on the deck: at its height (live: at 1.32 up the stairs, over E["deck"]'s 1.25, a carrier turned for
                # the goal and walked off their side)
                if gz <= E["deck"] or bz > uz - 0.2:
                    return point, True
                # a player's jump onto the deck from the bay floor, as a player did it 7 times (vehicles.ELEPHANT deck_jump);
                # the stairs once three jumps in 12 s did not get it up
                (jf, jl), (lf, ll, lz) = E["deck_jump"]
                now = getattr(s, "now", 0.0)
                tries = [t for t in getattr(s, "deck_jumps", ()) if now - t < 12.0]
                if DECK_JUMP and len(tries) < 3 and bz < 0.85:
                    # a run-up from behind it (live, Nov 11: a carrier walked back onto the take-off from the front and
                    # jumped with his momentum rearward, straight up and down again, 20 times in 90 s)
                    if bf <= jf - DECK_RUNUP + 0.3:
                        s.deck_runup = now
                    if now - getattr(s, "deck_runup", -99.0) < 3.0:
                        # at the take-off line, not 0.45 u short of it (live: jumped at -2.08 for a -1.8 take-off)
                        if jf - 0.1 <= bf <= jf + 0.5 and abs(bl - jl) < 0.45:
                            if not tries or now - tries[-1] > 1.5:
                                s.deck_jumps = tries + [now]
                            return world(lf, ll, lz), True, True    # at the take-off: jump forward onto the deck
                        return world(jf, jl, 0.6), True             # from the run-up on to the take-off
                    return world(jf - DECK_RUNUP, jl, 0.6), True    # along the bay floor to the run-up behind it
                k = (bf - sf) / (uf - sf)                           # (along the stairs' line, 0 foot .. 1 top)
                # on them: on the line and at their height there (live: the bay floor beside them read as on them, so a
                # carrier walked under them to their top's place again and again)
                on = (0.0 <= k <= 1.0 and abs(bl - sl - (ul - sl) * k) < 0.45
                      and bz > STAIR_FOOT_Z + (uz - STAIR_FOOT_Z) * k - 0.15)
                if on or math.hypot(bf - sf, bl - sl) < 0.35:
                    return world(uf, ul, uz), True                  # at the stairs' foot or on them: up
                return world(sf, sl, 0.6), True                     # along the bay floor to the stairs' foot
            if af - 0.8 <= bf <= tf + 0.3 and abs(bl - al) <= 0.8 and bz < 0.9:
                return world(tf, tl, 0.5), True                     # in the ramp's lane: up it
            return s.elephant_entry(me, world, (bf, bl, bz), (gf, gl, gz))
        return None

    ENTRY_TRIES, ENTRY_BAN = 3, 30.0    # jumps at one way in within 15 s with no progress, then it is left this long

    def elephant_entry(s, me, world, b, g):
        """Outside an Elephant (or on a tire well's top) with a goal inside: its way in (vehicles.ELEPHANT entries, the
        a player's climbs, and the rear ramp), the one with the least walk to its take-off plus from its last landing to the
        goal (a goal on the deck: a way onto the deck, else the bay's plus the climb up), round the hull to the take-off
        (people do not run into its side: "the bots need to stop running into the side of the elephant"), then its jumps.
        (where to head, straight[, jump])."""
        E = vehicles.ELEPHANT
        bf, bl, bz = b
        gf, gl, gz = g
        now = getattr(s, "now", 0.0)
        (af, al), (tf, tl) = E["ramp"]
        bans = getattr(s, "entry_ban", {})
        up = gz > E["deck"]
        climb = math.hypot(E["deck_jump"][1][0] - E["deck_jump"][0][0], E["deck_jump"][1][1] - E["deck_jump"][0][1])
        cands = [("ramp", (af, al), (tf, tl, 0.55), "bay", None)]
        # the open ways only: the rear ramp, the front entrance and the ramp's side, into the bay; up from its floor by the
        # deck jump or the stairs (way_in). Not the tire wells' two-jump climbs onto the deck (ELEPHANT_WELLS): live
        # Sandtrap Nov 12, 20 tries at an Elephant, 6 in; a bot at the ramp's foot took a well's climb for the deck,
        # fell off its top twice, and never walked up the ramp (the player: "they'll completely ignore the wide open
        # front and back")
        cands += [(name, steps[0][0], steps[-1][1], to, steps[0][1]) for name, to, steps in E["entries"]
                  if ELEPHANT_WELLS or to == "bay"]
        best = None
        for name, (xf, xl), (lf, ll, lz), to, first in cands:
            if bans.get(name, 0.0) > now:
                continue
            cost = math.hypot(bf - xf, bl - xl) + math.hypot(lf - gf, ll - gl) + (climb + 2.0 if up and to == "bay" else 0.0) \
                + (ENTRY_JUMP_COST if first is not None else 0.0)    # (a jump in can miss; the ramp is walked)
            if best is None or cost < best[0]:
                best = (cost, name, (xf, xl), first)
        if best is None:
            return world(af, al), False
        _, name, (xf, xl), first = best
        if math.hypot(bf - xf, bl - xl) < 0.45 and first is not None:
            if not TAKEOFF_Z[0] < bz < TAKEOFF_Z[1]:
                # the sand here is not where a player jumped from (live Nov 11: an Elephant driven onto a dune, its
                # tire wells jumped at from 1 to 2 u up for 56 s): that way is left, the next one taken
                s.__dict__.setdefault("entry_ban", {})[name] = now + s.ENTRY_BAN
                return s.elephant_entry(me, world, b, g)
            s.entry_try(now, name)
            return world(*first), True, True                       # at its take-off: the jump
        if name == "ramp" and math.hypot(bf - xf, bl - xl) < 0.45:
            return world(tf, tl, 0.5), True
        c = s.round_hull((bf, bl), (xf, xl))
        return world(*(c or (xf, xl))), False                      # to the take-off by the nav, round the hull

    def well_step(s, world, b):
        """On a tire well's top (an entry's landing that is not its last): on to its next jump ((where, straight[,
        jump])), else None."""
        bf, bl, bz = b
        for name, to, steps in vehicles.ELEPHANT["entries"]:
            for k, (_, (lf, ll, lz)) in enumerate(steps[:-1]):
                if math.hypot(bf - lf, bl - ll) < 1.2 and abs(bz - lz) < 0.4:
                    (nf, nl), (mf, ml, mz) = steps[k + 1]
                    if math.hypot(bf - nf, bl - nl) < 0.45:
                        s.entry_try(getattr(s, "now", 0.0), name)
                        return world(mf, ml, mz), True, True
                    return world(nf, nl, lz), True
        return None

    def entry_try(s, now, name):
        """A jump at a way into an Elephant: ENTRY_TRIES within 15 s (a second apart) and that way is left ENTRY_BAN s."""
        tries = s.__dict__.setdefault("entry_tries", {})
        t = [x for x in tries.get(name, ()) if now - x < 15.0]
        if t and now - t[-1] < 1.0:
            return
        t.append(now)
        tries[name] = t
        if len(t) >= s.ENTRY_TRIES:
            s.__dict__.setdefault("entry_ban", {})[name] = now + s.ENTRY_BAN
            tries[name] = []

    @staticmethod
    def round_hull(a, b):
        """A corner of the Elephant's hull (frame f, l; 0.8 u off it) to walk by when the straight way from a to b
        crosses it; None when it does not."""
        h0, h1, hw = vehicles.ELEPHANT["hull"]

        def crosses(p, q):
            for k in range(1, 20):
                f, l = p[0] + (q[0] - p[0]) * k / 20, p[1] + (q[1] - p[1]) * k / 20
                if h0 < f < h1 and abs(l) < hw:
                    return True
            return False
        if not crosses(a, b):
            return None
        corners = [(f, l) for f in (h0 - 0.8, h1 + 0.8) for l in (-(hw + 0.8), hw + 0.8)]
        # (at one: on to the next; never back to one farther from b than we are, it was oscillating there)
        here = math.hypot(a[0] - b[0], a[1] - b[1])
        corners = [c for c in corners if math.hypot(a[0] - c[0], a[1] - c[1]) > 0.5
                   and math.hypot(c[0] - b[0], c[1] - b[1]) < here] or corners
        ok = [c for c in corners if not crosses(a, c)]
        return min(ok or corners, key=lambda c: math.hypot(a[0] - c[0], a[1] - c[1]) + math.hypot(c[0] - b[0], c[1] - b[1]))

    def came_through(s, now, me, prev):
        """Map brain INTER-TELE-03: out of a teleporter (from 3 u of a pad to 2 u of its exit between two ticks) with a
        man seen or felt in the last 3 s nearer the pad it went in by: the chaser may follow, so it steps off the
        exit and watches it 3 s (move_to's stop in think, look_point) before it goes on. Easy never plans; a flag
        carrier runs on."""
        if s.p.tier == "novice" or me.has_flag:
            return
        pad = next(((a, b) for a, b in s.map.get("teleporters", ())
                    if (prev - a).flat() < 3.0 and (me.pos - b).flat() < 2.0), None)
        if pad is not None and any(b.source in ("eyes", "hit") and now - b.t < 3.0
                                   and (b.pos - pad[0]).flat() < (b.pos - pad[1]).flat() for b in s.per.beliefs.values()):
            s.tele_watch = (pad[1], now + 3.0, now)
            s.note("teleporter: watching its exit")

    def launches(s):
        """(where one goes in, where he comes out, seconds between) for the map's teleporters (at once) and the rides
        people made (people's links: a man cannon's, flagged ride, or a climb of 3+ u from a gravity lift's base; their
        airtime, about 2 s when not recorded). Worked out once."""
        L = getattr(s, "_launches", None)
        if L is None:
            L = [(a, b, 0.0) for a, b in s.map.get("teleporters", ())]
            for _, _, k, _ in getattr(s.T(), "hjumps", ()):
                to, ld = k.get("take_off"), k.get("land")
                if to and ld and (k.get("ride") or (ld[2] - to[2] > 3.0 and s.lift_near(to[0], to[1]) is not None)):
                    L.append((Vec(*to), Vec(*ld), float(k.get("air_s") or 2.0)))
            s._launches = L
        return L

    def arrival(s, now, me):
        """Map brain INTER-CANNON-05, the landing ambush (and the lift exit of INTER-LIFT-02, the teleporter exit of
        INTER-TELE-01): an enemy known in the last 0.5 s (seen, heard, on radar) on a launch, within 1.2 u of where one
        goes in, whose landing is within 25 u of us and in sight: the bot pre-aims the landing from then until 1.5 s
        after he is due there (s.arrive: where, due, until). Easy never plans. None: nobody on his way here."""
        if s.p.tier == "novice":
            return None
        a = getattr(s, "arrive", None)
        if a is not None and now < a[2]:
            return a[0]
        fresh = [b for k, b in s.per.beliefs.items() if isinstance(k, int) and now - b.t <= 0.5]
        for src, land, t in s.launches() if fresh else ():
            if (any((b.pos - src).flat() < 1.2 and abs(b.pos.z - src.z) < 1.5 for b in fresh)
                    and dist(me.pos, land) < 25.0 and s.T().los(eye(me), land + Vec(0, 0, 0.62))):
                s.arrive = (land, now + t, now + t + 1.5)
                s.note("landing: pre-aiming it")
                return land
        return None

    def tele_watching(s, now):
        """The teleporter exit it watches (came_through); None once the 3 s are up or anyone is seen or heard since."""
        w = getattr(s, "tele_watch", None)
        if w is None or now >= w[1] or any(b.t > w[2] for b in s.per.beliefs.values()):
            return None
        return w[0]

    def exit_held(s, me, j, point):
        """Map brain INTER-LIFT-01, INTER-CANNON-02, MOVE-01/02: never ride a lift, a man cannon or a big drop (jump j,
        from nav) into an enemy known at its exit: seen, heard, on radar or felt in the last 4 s (a callout names a
        zone, not a man: not counted) within 8 m of a lift's top or 10 m of another landing (2.6 / 3.3 units), or with a
        sightline onto it from within 25 u (exit_watched). "round": walk the way round (no more than 2.5 times as long)
        for 10 s while the goal stays put; "wait": there is none, stand at the take-off, 6 s at most, then go; "" take
        it. A hop over a gap commits to nothing and passes; Easy never plans a detour and rides. Nor does an Invasion
        attacker in phase 3: the defenders hold the spire top and the core by design, and its man cannons are the way
        up."""
        if s.p.tier == "novice" or getattr(s, "assaulting", False):
            return ""
        up, xy = j.z - me.pos.z, math.hypot(j.x - j.sx, j.y - j.sy)
        lift = s.lift_base(j, me) is not None
        if not (lift or abs(up) > 2.0 or xy > 6.0):
            return ""
        now, r = getattr(s, "now", 0.0), 2.6 if lift else 3.3
        if not s.exit_watched(now, j, r):
            return ""
        key = (round(j.sx, 1), round(j.sy, 1))
        go = getattr(s, "exit_go", None)
        if go and go[0] == key and now < go[1]:
            return ""                            # waited for it already: go
        T = getattr(s, "_terrain", None)
        if T is None:
            from .maps import terrain
            T = s._terrain = terrain(s.map)
        n = T._node(me.pos)
        walk = float(T._field(point, False, False, me.has_flag)[n])
        way = float(T._field(point, s.nav_jumps(), True, me.has_flag)[n])
        if math.isfinite(walk) and walk <= 2.5 * way + 15.0:
            s.round_until, s.round_goal = now + 10.0, point
            s.note("exit held: the way round")
            return "round"
        if s.held_wait(key):
            s.note("exit held: waiting")
            return "wait"
        return ""

    def exit_watched(s, now, ex, r):
        """Whether an exit (a lift's top, a landing, a teleporter's exit) is held: a man known in the last 4 s (seen,
        heard, on radar or felt; a callout names a zone, not a man: not counted) within r of it and 2.5 u of its height,
        or within 25 u with a line of sight onto it (INTER-LIFT-01: "or holds a sightline onto it")."""
        if s.uncovered(ex, r):
            return True
        T = s.T()
        return any(isinstance(k, int) and now - b.t <= 4.0 and (((b.pos - ex).flat() < r and abs(b.pos.z - ex.z) < 2.5)
                                                                 or (dist(b.pos, ex) < 25.0 and T.los(b.pos, ex)))
                   for k, b in s.per.beliefs.items())

    def exit_cover(s, land):
        """Where a man waiting at a lift's exit would stand: the nearest of LiDAR's cover spots (floor in front of a
        wall, Terrain.cover_spots) 3-10 u off the landing, on about its floor (1.5 u), that sees it. None: no such spot.
        Worked out once per landing."""
        memo = s.__dict__.setdefault("_exit_cover", {})
        key = (round(land.x, 1), round(land.y, 1), round(land.z, 1))
        if key not in memo:
            T, memo[key] = s.T(), None
            cs = getattr(T, "cover_spots", None)
            if cs is not None and len(cs):
                import numpy as np
                d = np.hypot(cs[:, 0] - land.x, cs[:, 1] - land.y)
                near = np.nonzero((d >= 3.0) & (d <= 10.0) & (np.abs(cs[:, 2] - land.z) < 1.5))[0]
                for k in near[np.argsort(d[near])]:
                    q = Vec(float(cs[k][0]), float(cs[k][1]), float(cs[k][2]))
                    if T.los(q, land):
                        memo[key] = q
                        break
        return memo[key]

    def held_wait(s, key):
        """Standing short of a held exit with no way round (key: the exit): True while it waits, 6 s at most; then it
        goes, and goes again for 20 s (exit_held, pad_held)."""
        now = getattr(s, "now", 0.0)
        go = getattr(s, "exit_go", None)
        if go and go[0] == key and now < go[1]:
            return False                         # waited for it already: go
        wait = getattr(s, "exit_wait", None)
        if wait is None or wait[0] != key or now - wait[2] > 1.0:
            wait = (key, now, now)
        s.exit_wait = (key, wait[1], now)
        if now - wait[1] > 6.0:
            s.exit_go = (key, now + 20.0)
            return False
        return True

    def uncovered(s, ex, r):
        """Map brain INTER-LIFT-03 / MOVE-02 ("Lifts are escape routes for carriers and ball holders only when the exit is
        held by a teammate"; "Carriers use them only when the exit is held by a teammate"): carrying the flag, the ball
        or a bomb, an exit (a lift's top, a cannon's landing, a teleporter's exit) with no teammate within r + 1 u of it
        and 2.5 u of its height counts as held: the way round when there is one, else 6 s at the take-off for one to get
        there (exit_held, pad_held). Not the Invasion core's carrier in phase 3 (its man cannons and lifts are the way:
        the player, live Spire, as exit_held)."""
        if not getattr(s, "carrying_now", False) or getattr(s, "assaulting", False):
            return False
        return not any((q - ex).flat() < r + 1.0 and abs(q.z - ex.z) < 2.5 for q in getattr(s, "mates_now", ()))

    def pad_held(s, me, point, **way):
        """Map brain INTER-TELE-01: never step onto a teleporter into an enemy known at its exit (as exit_held: seen,
        heard, on radar or felt in the last 4 s within 10 m, 3.3 u, of it, or with a sightline onto it from within 25 u:
        exit_watched). The way ahead (6 u of the route nav walks, way: its jump / human / safe, looked at 4 times a
        second) ending on a teleporter's pad with the goal elsewhere (the walk down the field stops there: the way on is
        the pad's link): "round", the way round as at a held drop (no more than 2.5 times as long, the teleporters
        costed as walls: Terrain no_tele; move_to walks it 10 s while the goal stays put); none: True, it stands short
        of the pad, 6 s at most (held_wait). Easy never plans."""
        pads = s.map.get("teleporters", ())
        if s.p.tier == "novice" or not pads:
            return False
        now = getattr(s, "now", 0.0)
        c = getattr(s, "_pad_ahead", None)
        if c is None or now >= c[0] or (point - c[2]).flat() > 1.0 or (me.pos - c[3]).flat() > 1.0:
            end = ([me.pos] + s.T().path_ahead(me.pos, point, n=24, **way))[-1]
            ex = next((b for a, b in pads if (end - a).flat() < 1.0 and abs(end.z - a.z) < 2.0 and (point - a).flat() > 2.0),
                      None)
            c = s._pad_ahead = (now + 0.25, ex, point, me.pos)
        ex = c[1]
        if ex is None or not s.exit_watched(now, ex, 3.3):
            return False
        T = s.T()
        n = T._node(me.pos)
        walk = float(T._field(point, **dict(way, no_tele=True))[n])
        if walk < T.BARRIER_COST and walk <= 2.5 * float(T._field(point, **way)[n]) + 15.0:
            s.tele_round = (now + 10.0, point)
            s.note("teleporter exit held: the way round")
            return "round"
        if s.held_wait((round(ex.x, 1), round(ex.y, 1))):
            s.note("teleporter exit held: waiting")
            return True
        return False

    def carrier_take_off(s, start, land):
        """A carrier's take-off for a jump: up to 0.6 u (and no more than 30% of the way) nearer the landing than the
        person's, as far as the floor goes on (its jump peaked 0.3 u up, the delivery platform's lip 0.33 u over the
        take-off, and it landed short on the lip below it again and again)."""
        d = Vec(land.x - start.x, land.y - start.y, 0.0)
        n = d.flat()
        if n < 0.5:
            return start
        T = s.T()
        for k in (0.6, 0.4, 0.2):
            p = start + d * (min(k, 0.3 * n) / n)
            if T.ground_ok(p.x, p.y, start.z + 0.4, drop=1.0):     # (floor under it: not out over a gap)
                return Vec(p.x, p.y, start.z)
        return start

    def lineup_point(s, me, j):
        """Where a carrier lines up for a person's running jump j: on the line of his run (run-up to take-off), 1.2 u
        behind the run-up (0.8, 0.5 where the floor ends sooner), on floor and in sight of the run-up. None: no room
        behind it (straight at the run-up, as everyone else goes)."""
        lane = Vec(j.sx - j.rx, j.sy - j.ry, 0.0)
        n = lane.flat()
        if n < 0.05:
            return None
        T = s.T()
        run = Vec(j.rx, j.ry, me.pos.z)
        for d in (1.2, 0.8, 0.5):
            p = run - lane * (d / n)
            if T.ground_ok(p.x, p.y, me.pos.z + 0.4, drop=1.0) and T.los(p + Vec(0, 0, 0.5), run + Vec(0, 0, 0.5)):
                return Vec(p.x, p.y, me.pos.z)
        return None

    def judge_jump(s, me):
        """A planned jump's outcome once it is down (1.5 s on, or the long fall's window): more than 1 u from its landing
        on the flat or 0.4 u under it is short. Short twice: this bot leaves that jump (by its take-off) for 60 s and
        goes another way (jump_blocked); jumps were judged only in LiDAR mode, so a carrier tried one for good.
        (upstream 0.3.0, build 20261114-1215) Judged by its nearest approach to the landing while down on the landing's
        level (not rising past it), not where it stood 1.5 s on: a bot that landed and ran on was 3 u off and "short"
        (his live Lockout, Nov 14: a 0.8 u hop 0 landed of 3). Each result is also queued (jump_results) for live_bots
        to count on the map's LiDAR link (HumanWatch.bot_jump: bot_ok / bot_fail; maps.usable_links drops a link with 3
        shorts and none landed). (custom, Nov 24) Our layout memory (lore.add_jump) gets the same result."""
        t = getattr(s, "jump_try", None)
        now = getattr(s, "now", 0.0)
        if t is None:
            return
        key, land, _ = t
        if getattr(s, "jump_near_of", None) is not t:
            s.jump_near_of, s.jump_near = t, 1e9
        if land.z - 0.4 < me.pos.z < land.z + 0.6 and me.vel.z <= 0.5:
            s.jump_near = min(s.jump_near, (me.pos - land).flat())
        if now < max(t[2] + 1.5, getattr(s, "jump_until", 0.0) + 0.3):
            return
        s.jump_try = None
        made = s.jump_near <= 1.0
        res = s.__dict__.setdefault("jump_results", [])      # (live_bots: counted on the map's link, bot_ok / bot_fail)
        res.append((key, (land.x, land.y, land.z), made))
        del res[:-20]
        lb = s.lore()
        if lb is not None:                  # (custom, Nov 19) the layout's memory of it: jump_learned_bad
            lb.add_jump(key, made)
        if made:
            return
        fails = s.__dict__.setdefault("jump_fails", {})
        n = fails.get(key, (0, 0.0))[0] + 1
        fails[key] = (n, now + 60.0)
        s.note(f"jump: short of its landing ({n})")

    def jump_blocked(s, nxt):
        """Whether a jump (a JumpVec, by its take-off) fell short twice for this bot in the last 60 s (judge_jump), or a
        people's route (a RouteVec, by its first point) ended short of its end twice (judge_route)."""
        at = (nxt.path[0][0], nxt.path[0][1]) if hasattr(nxt, "path") else (nxt.sx, nxt.sy)
        f = getattr(s, "jump_fails", {}).get((round(at[0], 1), round(at[1], 1)))
        return f is not None and f[0] >= 2 and getattr(s, "now", 0.0) < f[1]

    def jump_learned_bad(s, me, nxt, point):
        """(custom, Nov 19) Legendary and up: a jump (a route) bots kept falling short of on this layout over matches
        (Lore.jump_bad), with a walking way to point: banned as two shorts of its own would (jump_fails, 60 s), so the
        walk goes round it all (move_to). Without a walking way it is still tried."""
        lb = s.lore()
        if lb is None:
            return False
        at = (nxt.path[0][0], nxt.path[0][1]) if hasattr(nxt, "path") else (nxt.sx, nxt.sy)
        key = (round(at[0], 1), round(at[1], 1))
        if not lb.jump_bad(key):
            return False
        try:
            if not s.T().reaches(me.pos, point):
                return False
        except Exception:
            return False
        s.__dict__.setdefault("jump_fails", {})[key] = (2, getattr(s, "now", 0.0) + 60.0)
        s.note("jump: this layout's bots keep falling short of it, another way")
        return True

    def judge_route(s, me):
        """A people's route just left (done, too slow, or pushed off): over 1 u from its end on the flat or 0.8 u under
        it is short, counted as a short jump is (judge_jump). Live Boneyard 20261105-031842: attackers walked the ramp
        route under phase 1's territories along the floor under it, z -10 for an end at -6, again and again."""
        key, end = getattr(s, "route_key", None), getattr(s, "route_end", None)
        s.route_key = s.route_end = None
        if key is None:
            return
        made = (me.pos - end).flat() <= 1.0 and me.pos.z > end.z - 0.8
        lb = s.lore()
        if lb is not None:                  # (custom, Nov 19) the layout's memory of it: jump_learned_bad
            lb.add_jump(key, made)
        if made:
            return
        fails = s.__dict__.setdefault("jump_fails", {})
        n = fails.get(key, (0, 0.0))[0] + 1
        fails[key] = (n, getattr(s, "now", 0.0) + 60.0)
        s.note(f"route: short of its end ({n})")

    def off_lost_floor(s, me, nxt):
        """Standing on a floor the nav lacks (a ledge or piece its cell lost to the floors under it): the nav's next point
        is right under the bot, so the walk stops dead (live Boneyard 20261105-015943: an attacker stood 110 s at
        (279.45, 110.52, -5.87), the cell's floors -9.89 / -8.48, its next point there at -8.48). Where to step off: the
        nearest spot round it with a nav floor at its own height; None when the next point is not under it."""
        if hasattr(nxt, "sx") or (nxt - me.pos).flat() > 0.3 or me.pos.z - nxt.z < 1.2:
            return None
        T = s.T()
        j, i = T._cell(me.pos)
        if any(abs(float(z) - me.pos.z) < 0.6 for z in T.lz[:, j, i] if z == z):
            # its own floor is in the nav: the point under it is a drop the nav planned, not a lost floor (live
            # Boneyard 20261105-064324, the issue #4 stairs (256.9, 106.1, -5.0): "step off" 368 times against "step
            # down" 199 over the tread's edge to the -6.15 floor, 31.9 s; four more spells there 12-14 s)
            return None
        for r in (0.75, 1.5, 2.25):
            for k in range(8):
                a = k * math.pi / 4
                x, y = me.pos.x + math.cos(a) * r, me.pos.y + math.sin(a) * r
                if not T.inside(x, y):
                    continue
                j, i = T._cell(Vec(x, y, me.pos.z))
                if any(abs(float(z) - me.pos.z) < 0.6 for z in T.lz[:, j, i] if z == z):
                    return Vec(x, y, me.pos.z)
        return None

    def ride_lift(s, me, act):
        """On a gravity lift ride (s.lift_ride: base, landing, start): into the column's middle and stay there while it
        lifts, then off toward the landing once above it. A ride used to be run as a jump: steered at the landing 3+
        units aside it left the column before rising, and the edge guard pulled it back to the floor ("air steer back"
        446 times at Construct's lifts; CTF runners waited 80 s at the bottom of one, the player's objective list).
        False when the ride is over (landed, failed, or too long)."""
        base, land, t0 = s.lift_ride
        now = getattr(s, "now", 0.0)
        landed = me.pos.z >= land.z - 0.6 and (me.pos - land).flat() < 1.2
        failed = now - t0 > 3.0 and me.pos.z < base.z + 1.0 and (me.pos - base).flat() > 2.5
        # never into the column 3 s on and no higher than where the ride began: the way in is barred from here (a
        # people's ride from Construct's middle floor 3 u over the well: a bot pushed at its rim 20+ s, ride after ride,
        # the unstuck wiggle off for a ride; sim A/B Nov 4). This bot leaves that take-off for 60 s (jump_blocked)
        z0, key = getattr(s, "lift_from", (me.pos.z, None))
        # (beside the column or on a floor over its base: the ledge round Construct's wells is 0.9 u off the middle)
        stalled = now - t0 > 3.0 and me.pos.z < z0 + 1.0 and ((me.pos - base).flat() > 0.6 or me.pos.z > base.z + 1.5)
        # (custom, Nov 18) in the column's middle LIFT_DEAD_S and not lifted: no lift here (LIFT_DEAD_S)
        if (me.pos - base).flat() <= 0.6 and me.pos.z < min(z0, base.z) + 0.5:
            if getattr(s, "lift_in", (None, 0.0))[0] != t0:
                s.lift_in = (t0, now)
        else:
            s.lift_in = (None, 0.0)
        lin = getattr(s, "lift_in", (None, 0.0))
        dead = lin[0] == t0 and now - lin[1] > LIFT_DEAD_S
        if (stalled or dead) and key is not None:
            # every people's take-off into this column from about this height (Construct: 3-4 a lift off the middle
            # floor, 3 s lost at each in turn)
            ban = now + (LIFT_DEAD_BAN if dead else 60.0)
            fails = s.__dict__.setdefault("jump_fails", {})
            fails[key] = (2, ban)
            for _, _, k, _ in getattr(s.T(), "hjumps", ()):
                to = k["take_off"]
                if math.hypot(to[0] - base.x, to[1] - base.y) < 3.0 and abs(to[2] - z0) < 1.0:
                    fails[(round(to[0], 1), round(to[1], 1))] = (2, ban)
            s.note("lift: in it and not lifted, no lift here" if dead else "lift: no way into the column from here")
        if landed or failed or stalled or dead or now - t0 > 12.0:
            s.lift_ride = None
            return False
        if me.pos.z > land.z + 0.3:
            s.steer(me, land, act, True, arrive=0.05)        # above the landing floor: step off onto it
        elif (me.pos - base).flat() > 0.3:
            s.steer(me, base, act, True, arrive=0.05)        # into the column's middle
        else:
            act.forward, act.strafe = 0.0, 0.0               # in it: the lift carries us
        act.jump = False
        s.nav_cmd = (act.forward, act.strafe)
        return True

    def move_to(s, me, point, act, nav):
        # skilled players know the jumps (gaps, ledges, crates); every bot, Easy too, uses the jumps
        # people made on this map and routes bots confirmed (LiDAR links): navigation, not combat
        # (the player: Easy bots jump to get around, never as a fighting trick)
        if getattr(s, "lift_ride", None) and s.ride_lift(me, act):
            return
        if getattr(s, "cannon_ride", None) and s.ride_cannon(me, act):
            return
        lp = s.lift_detour(me, point)            # (custom, Nov 18) up by a lift, on a roll (LIFT_P)
        if lp is True:
            if getattr(s, "cannon_ride", None):
                s.ride_cannon(me, act)
            else:
                s.ride_lift(me, act)
            return
        if lp is not None:
            point = lp
        way = s.way_in(me, point)
        if way is not None:                      # a goal in an Elephant's bay (Sandtrap's flags): its own way in
            point, straight = way[:2]
            if straight:
                s.final_step_until = s.exact_until = getattr(s, "now", 0.0) + 0.3   # (the level's floor is not the bay's)
                s.wp = point
                s.steer(me, point, act, True, arrive=0.02)
                s.nav_cmd = (act.forward, act.strafe)
                if len(way) > 2 and way[2]:
                    # (upstream 0.3.0, build 20261112-1632) a jump at a way in: the edge guard lets it go (follow_route's)
                    act.jump = True
                    s.planned_jump, s.jump_land = True, point
                    s.note("elephant: jumping in")
                else:
                    s.note("elephant: up the ramp, along the bay")
                return
        route = getattr(s, "route", None)
        lu = getattr(s, "route_lineup", None)
        if route and lu is not None:             # back to the run-up first (below), then in along the person's way
            if (me.pos - lu).flat() > 0.35 and getattr(s, "now", 0.0) < s.route_until:
                s.steer(me, lu, act, True, arrive=0.02)
                s.planned_jump, s.jump_land = True, lu
                return
            s.route_lineup = None
            route = s.route = [q for q in route if (q[0] - lu).flat() > 0.01] or route
        if route:                                # inside a route people use: follow it as they did it
            near = min(range(len(route)), key=lambda k: (me.pos - route[k][0]).flat())
            jump = any(q[1] & ROUTE_JUMP for q in route[:near])   # (a take-off it came at from beside: jump here)
            del route[:near]                     # pushed ahead (or skipped a point): carry on from here
            while len(route) > 1 and (me.pos - route[0][0]).flat() < 0.4:
                jump |= bool(route.pop(0)[1] & ROUTE_JUMP)   # a take-off people jumped from: jump here
            full = getattr(s, "route_full", None)
            if jump and full and len(full) > 1 and getattr(s, "lineups", 0) < 2:
                # the hop goes along the person's way at the take-off, not across it: coming at it from the side (B15
                # Elite 7 at 52.8 s from the east, the hop north-west off the plank's side onto the floor under it;
                # 9 such "short of its end" a Boneyard match, then the route banned and the bots wiggling at the
                # plank's lip) it goes back to the person's run-up and runs in again (twice at most)
                k = next((k for k, q in enumerate(full) if q[1] & ROUTE_JUMP), None)
                if k is not None and k + 1 < len(full):
                    a, b = full[k][0], full[k + 1][0]
                    way_h, mv = math.atan2(b.y - a.y, b.x - a.x), me.vel
                    if mv.flat() > 0.8 and abs(wrap(math.atan2(mv.y, mv.x) - way_h)) > 0.7:
                        s.route, s.lineups, jump = list(full), getattr(s, "lineups", 0) + 1, False
                        s.route_lineup, s.route_until = full[0][0], getattr(s, "now", 0.0) + 6.0
                        s.note("route: lining up at its run-up")
                        s.steer(me, full[0][0], act, True, arrive=0.02)
                        s.planned_jump, s.jump_land = True, full[0][0]
                        return
            if ((len(route) == 1 and (me.pos - route[0][0]).flat() < 0.4) or getattr(s, "now", 0.0) > s.route_until
                    or (me.pos - route[0][0]).flat() > 3.0):   # done, too slow, or a fight took us away
                s.route = None
                s.judge_route(me)
            else:
                s.follow_route(me, act, jump)
                return
        grab = getattr(s, "grab_point", None) if way is None else None   # (round an Elephant: no stand moves)
        onto = getattr(s, "grab_onto", None)
        if onto is not None and s.goal[0] == "objective" and grab is not None:
            if ((onto - me.pos).flat() < 0.6 and abs(onto.z - me.pos.z) < 0.6) or getattr(s, "now", 0.0) > s.grab_onto_until:
                s.grab_onto = None           # on the stand's level (or given up): the last steps straight in, below
            else:
                point = onto                 # up the way people jumped onto it (the nav's jump links), not at the ring
                s.note("stand: up by people's jump")
        rnd = getattr(s, "grab_round", None)
        if rnd is not None and s.goal[0] == "objective" and grab is not None and (rnd - grab).flat() < 3.0:
            # round the stand to another side (move_to's last steps below chose it), by the nav, all the way even past
            # 4 u out (Spire, live: the nav ends every way to the core on its south-west side, a 1.1 u step and a
            # shield door, bots pushed there 50 s 1.8 u off it; the one pickup came from the north-east's 0.7 u ring,
            # 20 u round the platform)
            now = getattr(s, "now", 0.0)
            if (rnd - me.pos).flat() > 0.5 and now - s.grab_round_t < 25.0:   # (12 s: turned back 12.9 u out on the
                s.steer(me, nav(me.pos, rnd), act, True, arrive=0.05)          # ~20 u way round, live)
                s.exact_until = now + 0.3
                s.note("stand: round to another side")
                return
            s.grab_round, s.grab_best, s.grab_t, s.grab_side_t = None, 99.0, now, now
            s.grab_w = s.grab_side_d = 99.0
        near = (point - me.pos).flat()
        if (s.goal[0] == "objective" and near < 4.0 and abs(point.z - me.pos.z) < 1.5
                and (s.no_floor_at(point) or (grab is not None and (grab - point).flat() < 1.0))
                and (near < 1.6 and abs(point.z - me.pos.z) < 1.0 or not s.T().reaches(me.pos, point, jump=s.nav_jumps(),
                                                                                       human=True))):
            # (only the last 1.6 u on its level, or when the nav has no way: Spire's core plateau has a walked ramp in
            # the nav since, and straight in from its north-east side was the 0.7 u edge bots jumped at 365 times) the
            # last steps onto a spot the nav has no floor for, straight in: Spire's Invasion core sits on a platform the
            # nav lost (its cell keeps the four floors under it); attackers stood 2.6 u off it for four minutes and
            # never took the core (live). And onto an objective to pick up, all the way: Breakpoint's bomb, attackers
            # came within 0.7-1.5 u for a second or two and drifted off, 256 s without a pickup
            target = grab if grab is not None and (grab - point).flat() < 1.0 else point
            now = getattr(s, "now", 0.0)
            d = (target - me.pos).flat()
            key = (round(target.x), round(target.y))
            if getattr(s, "grab_key", None) != key:
                s.grab_key, s.grab_best, s.grab_t, s.grab_side_t, s.grab_round = key, d, now, now, None
                s.grab_w, s.grab_side_d, s.grab_wz, s.grab_close_t = d, d, me.pos.z, None
            # in under 0.8 u 3 s and still not taken (take: Use held, the view on it): this side does not reach (Spire,
            # live: a runner pushed 45 s at 0.62 u east of the core; the pickups came from its west side at 0.25 u)
            s.grab_close_t = None if d >= 0.8 else getattr(s, "grab_close_t", None) or now
            close_stuck = s.grab_close_t is not None and now - s.grab_close_t > 3.0
            s.final_step_until = s.exact_until = now + 0.3   # (edge_guard: the floor there is real)
            s.wp = target                    # (look_point: facing it, not backing in at the last waypoint)
            hop = getattr(s, "grab_hop", None)
            if hop is not None and now - hop < 1.4:
                # a running jump: back off half a second, run at it, jump on the run once back where it stuck (+0.5 u)
                # or at 1.2 s (Spire, live: 341 standing hops against the stand's ring never got on; the one pickup
                # came from a running jump onto it; a jump 0.25 s into the run went off still moving away)
                if now - hop < 0.5:
                    s.steer(me, me.pos + (me.pos - target) * (2.0 / max(0.1, d)), act, True, arrive=0.05)
                else:
                    s.steer(me, target, act, True, arrive=0.05)
                    act.jump = d < getattr(s, "grab_hop_d", 0.0) + 0.5 or now - hop > 1.2
                    if act.jump:
                        s.grab_hop = now - 1.3   # (one jump, then on in)
                s.note("stand: running jump")
                return
            s.grab_hop = None
            s.steer(me, target, act, True, arrive=0.05)
            # under 0.3 u closer in a second: it stands on something (Spire's core sits 0.7 u up on its stand ring;
            # attackers stood 2.5 u off it for four minutes, live): jump at it. Measured over the whole second:
            # sliding along the ring gained 0.01 u a tick, and a clock reset at every 0.1 u never let a hop come
            # (live, bot 9 for 4 s). Under 0.6 u in 3.5 s: try another side
            if getattr(s, "grab_w", None) is None or d < s.grab_best:
                s.grab_best = d
            if now - s.grab_t > 1.0:
                # (up 0.5 u is progress too: a jump that got onto the core's plateau, 1 u over the floor round it, was
                # followed by another run-up whose back-off walked off it again, live)
                up = me.pos.z - getattr(s, "grab_wz", me.pos.z) > 0.5
                if getattr(s, "grab_w", 99.0) - d < 0.3 and d > 0.8 and not up:
                    s.grab_hop, s.grab_hop_d = now, d
                s.grab_t, s.grab_w, s.grab_wz = now + (1.4 if s.grab_hop == now else 0.0), d, me.pos.z
                if up:
                    s.grab_side_t, s.grab_side_d = now, d
            if now - s.grab_side_t > 3.5 and (getattr(s, "grab_side_d", 99.0) - d < 0.6 and d > 0.8 or close_stuck):
                # the far side first, then either flank: a spot 3 u out on our own floor's level (a path reaches it; the
                # stand's raised strip 2.2 u out does not), not over the edge
                here = math.atan2(me.pos.y - target.y, me.pos.x - target.x)
                T = s.T()
                # first a jump people made onto the stand (Spire's core: tonight's attackers hopped at its 1.2 u ring
                # from 2.8 u for 10 s and more, no pickup in two games; LiDAR has a person's jump onto it from the east)
                land = None if close_stuck else s.jump_onto(me, target)    # (close in: a jump lands it here again)
                s.grab_close_t = None
                if land is not None:
                    s.grab_onto, s.grab_onto_until = land, now + 15.0
                else:
                    s.note(f"stand: no people's jump up ({getattr(s, 'onto_why', '')})")
                    for turn in (math.pi, math.pi / 2, -math.pi / 2):
                        p = target + Vec(math.cos(here + turn), math.sin(here + turn), 0) * 3.0
                        if T.ground_ok(p.x, p.y, me.pos.z + 0.4, drop=0.8):
                            s.grab_round, s.grab_round_t = Vec(p.x, p.y, me.pos.z), now
                            break
                    else:
                        s.grab_side_t = now      # no other side to try: straight in again
            if now - s.grab_side_t > 3.5:
                s.grab_side_t, s.grab_side_d = now, d
            return
        rg = getattr(s, "round_goal", None)                 # (walking round a held exit to here: no people's jumps)
        people = rg is None or getattr(s, "now", 0.0) >= s.round_until or (point - rg).flat() > 3.0
        way = dict(jump=s.nav_jumps() and people, human=people, safe=me.has_flag)   # (a carrier: round big drops)
        now_ = getattr(s, "now", 0.0)
        if people and any(f[0] >= 2 and now_ < f[1] and math.hypot(k[0] - me.pos.x, k[1] - me.pos.y) < 6.0
                          for k, f in getattr(s, "jump_fails", {}).items()):
            # a person's jump or route banned here (jump_blocked): the walking way all round it, not only where the
            # nav offers the route. Asked with people's ways from a step off the route's start, the nav sent the bot
            # back to its run-up, where the ban sent it to the walking way's lip, and so on: live Boneyard B21, Elite 9
            # 24.6-104.7 s at the plank's foot (251, 82, -10), its next point flipping run-up / lip every 0.3-0.5 s
            # (replay_think: the writer is move_to's own nav)
            way = dict(safe=me.has_flag)
        tr = getattr(s, "tele_round", None)                 # (walking round a held teleporter exit: no teleporters)
        if tr is not None and getattr(s, "now", 0.0) < tr[0] and (point - tr[1]).flat() <= 3.0:
            way["no_tele"] = True
        s.judge_jump(me)
        nxt = nav(me.pos, point, **way)
        if nxt is None:
            # no way from or to a place off the numbers (Terrain.nav: a NaN; the sim's Halo 2 Lockout Assault): stand
            # this tick rather than crash it
            act.forward = act.strafe = 0.0
            s.nav_cmd = (0.0, 0.0)
            return
        if (hasattr(nxt, "sx") or hasattr(nxt, "path")) and (s.jump_blocked(nxt) or s.jump_learned_bad(me, nxt, point)):
            nxt = nav(me.pos, point, safe=me.has_flag)          # a jump (a route) it fell short of twice: another way
        off = s.off_lost_floor(me, nxt)
        if off is not None:
            s.steer(me, off, act, True)
            s.nav_cmd = (act.forward, act.strafe)
            s.note("floor not in the nav: step off")
            return
        held = hasattr(nxt, "sx") and s.exit_held(me, nxt, point)
        pad = not held and s.pad_held(me, point, **way)
        if held == "round":
            nxt = nav(me.pos, point, safe=me.has_flag)
        elif pad == "round":
            nxt = nav(me.pos, point, **dict(way, no_tele=True))
        elif held or pad:
            act.forward = act.strafe = 0.0                      # no way round: wait at the take-off, short of the pad
            s.nav_cmd = (0.0, 0.0)
            return
        if hasattr(nxt, "path"):                 # the way into a route: take it
            s.route = [(Vec(*q[:3]), q[3]) for q in nxt.path]
            s.route_full, s.lineups, s.route_lineup = list(s.route), 0, None
            s.route_until = getattr(s, "now", 0.0) + 3.0 + sum((a[0] - b[0]).flat() for a, b in zip(s.route, s.route[1:])) / 0.8
            s.route_key, s.route_end = (round(nxt.path[0][0], 1), round(nxt.path[0][1], 1)), s.route[-1][0]   # judge_route
            s.follow_route(me, act, False)
            return
        if hasattr(nxt, "sx"):                   # a jump: run to the take-off spot, jump, land
            lift = s.lift_base(nxt, me)
            if lift is not None:                 # a person's ride up a gravity lift: ride it
                s.lift_ride = (lift, Vec(nxt.x, nxt.y, nxt.z), getattr(s, "now", 0.0))
                s.lift_from = (me.pos.z, (round(nxt.sx, 1), round(nxt.sy, 1)))   # (ride_lift: stalled at the rim)
                s.ride_lift(me, act)
                return
            air = s.cannon_of(nxt)
            if air is not None:                  # a man cannon the owner drew: onto its pad, thrown to the landing
                s.cannon_ride = (Vec(nxt.sx, nxt.sy, me.pos.z), Vec(nxt.x, nxt.y, nxt.z), getattr(s, "now", 0.0), air, None)
                s.note("man cannon: riding")
                s.ride_cannon(me, act)
                return
            start = Vec(nxt.sx, nxt.sy, me.pos.z)
            if me.has_flag:                      # carrying: its jump falls short, so it goes later, nearer the landing
                start = s.carrier_take_off(start, nxt)
            if not math.isnan(nxt.rx):           # a person's jump: from his run-up spot, at speed
                # a person made it, so the edge guard trusts the run-up and take-off (Spire, live: the core carrier's
                # way down is a person's 35 u jump into the lift column; 1078 "edge stop"s, 200 s on the top)
                s.final_step_until = s.exact_until = getattr(s, "now", 0.0) + 0.3
                key = (round(nxt.sx, 2), round(nxt.sy, 2))
                now = getattr(s, "now", 0.0)
                if getattr(s, "runup_key", None) != key:
                    old = getattr(s, "runup_key", None)
                    # (custom, Nov 28) a carrier switching between people's hops a step apart keeps one clock for them
                    # all (hop_t0), so its lineup's 4 s and the run-up's give-up still end it, 9 s at most as for one
                    # hop: three hops off Tempest's mid ledge, each switch a new clock, lined it up back and forth
                    # for 24 s until it died (the owner's report 20261128-193558)
                    nearby = (me.has_flag and old is not None and math.hypot(old[0] - key[0], old[1] - key[1]) < 2.0
                              and now - getattr(s, "runup_t", -9.0) < 2.0)
                    s.runup_key, s.runup_done, s.runup_t0 = key, False, now
                    if not nearby:
                        s.hop_t0 = now
                    s.lineup = s.lineup_point(me, nxt) if me.has_flag and now - s.hop_t0 <= 4.0 else None
                run = Vec(nxt.rx, nxt.ry, me.pos.z)
                lane = Vec(nxt.sx - nxt.rx, nxt.sy - nxt.ry, 0.0)
                rel = me.pos - run
                along = (rel.x * lane.x + rel.y * lane.y) / max(lane.flat(), 1e-6)     # past the run-up (> 0) or behind
                side = abs(rel.x * lane.y - rel.y * lane.x) / max(lane.flat(), 1e-6)   # off the run's line
                if not s.runup_done and getattr(s, "lineup", None) is not None:
                    # a carrier lines up behind the run-up first, so it runs at the take-off along the person's run with
                    # its momentum on the jump (live Spire: VaporRaven came at the player's drop onto the heat vent from
                    # the side, lost its footing 0.6 s on the bump by the run-up, circled 1.65 s, passed its take-off
                    # 0.68 u off, slid off the rim; the core fell where no bot reached it). 4 s at it: as before
                    lined = getattr(s, "hop_t0", s.runup_t0)       # (custom, Nov 28: the carrier's clock for its hops)
                    if (me.pos - s.lineup).flat() < 0.35 or (along < -0.25 and side < 0.25) or now - lined > 4.0:
                        s.lineup, s.runup_t0 = None, now
                    else:
                        far = now - lined > 3.0 and (me.pos - s.lineup).flat() > 0.5
                        s.steer(me, nav(me.pos, s.lineup) if far else s.lineup, act, True, arrive=0.02)
                        s.nav_cmd, s.runup_t = (act.forward, act.strafe), getattr(s, "now", 0.0)
                        return
                if not s.runup_done and (rel.flat() < (0.35 if me.has_flag else 0.3)
                                         or (me.has_flag and along >= 0.0 and side < 0.35)
                                         or (0.3 <= along <= lane.flat() and side < 0.75)):
                    # (anyone already on the run's line past the run-up runs on from there: live Boneyard B14 / B18
                    # phase 3, attackers going back 2.8 u to the person's run-up on the narrow walkway to the drop at
                    # (265.67, 89.63), giving way to each other, 5.5 s a pass, 1,250+ rows a match there; replay_think)
                    s.runup_done = True              # (a carrier: passing it within 0.35 u, not circling back to it)
                late = now - s.runup_t0 > s.RUNUP_GIVE_UP or (
                    me.has_flag and now - getattr(s, "hop_t0", now) > s.RUNUP_GIVE_UP + 4.0)   # (custom, Nov 28)
                if not s.runup_done and late and (me.pos - start).flat() < 2.5:
                    # not at the run-up in RUNUP_GIVE_UP s, the take-off this near on its level: from here (live
                    # Boneyard 20261105-033712 / 035632, the drop to the core: 3-6 attackers at a time bunched on the
                    # way to the person's run-up 2.8 u behind the take-off, queued on each other, 17,000-24,000 rows of
                    # phase 3 there, none dropped)
                    s.runup_done = True
                    s.note("run-up not reached: from here")
                if not s.runup_done:
                    # straight at the run-up; still more than half a unit off after 3 s: by the walk graph
                    # (straight from the floor below pushed 28 times into the ledge under it, Lockout)
                    slow = now - s.runup_t0 > 3.0 and (me.pos - run).flat() > 0.5
                    s.steer(me, nav(me.pos, run) if slow else run, act, True, arrive=0.02)
                    s.nav_cmd, s.runup_t = (act.forward, act.strafe), getattr(s, "now", 0.0)
                    return
            if (me.pos - start).flat() > 0.35:
                s.steer(me, start, act, True, arrive=0.02)
                s.exact_until = getattr(s, "now", 0.0) + 0.3
                # the run to a take-off at the edge: the guard's probes saw the void past it and held
                # bots at the run-up for minutes (Lockout); trust it like the path, no braking
                s.nav_cmd, s.runup_t = (act.forward, act.strafe), getattr(s, "now", 0.0)
                return
            act.jump = True
            s.planned_jump = True                # a gap on purpose: the edge guard lets it pass
            s.jump_try = ((round(nxt.sx, 1), round(nxt.sy, 1)), Vec(nxt.x, nxt.y, nxt.z), getattr(s, "now", 0.0))   # (judge_jump)
            nxt = Vec(nxt.x, nxt.y, nxt.z)
            s.jump_land = nxt
        elif not s.segment_ok(me, nxt):
            nxt = nav(me.pos, point, lookahead=1)    # a corner-cutting waypoint over the void: next cell
        # only the final destination counts as "arrived"; a near path point still pulls us on
        s.wp = nxt                     # the next waypoint (brain/equipment.py: a jetpack up a ledge)
        s.steer(me, nxt, act, True, arrive=0.3 if dist(me.pos, point) < 0.5 else 0.02)
        s.nav_cmd = (act.forward, act.strafe)    # on the path: the edge guard trusts the nav near

    def follow_route(s, me, act, jump):
        """Toward the route's next point, crouched where people crouched, jumping where they
        jumped. A person walked it alive, so the edge guard trusts it (over a gap: fly on to the
        next point)."""
        p, flags = s.route[0]
        s.steer(me, p, act, True, arrive=0.02)
        act.crouch = bool(flags & ROUTE_CROUCH)
        act.jump = jump
        s.planned_jump, s.jump_land = True, p

    def no_floor_at(s, p):
        """The nav has no floor within 0.6 u of p's height in p's cell (a surface it lost: move_to's last steps)."""
        T = getattr(s, "_terrain", None)
        if T is None:
            from .maps import terrain
            T = s._terrain = terrain(s.map)
        j, i = T._cell(p)
        return not any(math.isfinite(z) and abs(z - p.z) < 0.6 for z in T.lz[:, j, i].tolist())

    @staticmethod
    def walk_cone(me, look, walk, cone=LOOK_CONE):
        """The look point turned to within cone of the walking direction walk (radians), same distance and height."""
        d = look - me.pos
        r = d.flat()
        if r < 1e-6:
            return look
        diff = wrap(math.atan2(d.y, d.x) - walk)
        if abs(diff) <= cone:
            return look
        a = walk + math.copysign(cone, diff)
        return Vec(me.pos.x + math.cos(a) * r, me.pos.y + math.sin(a) * r, look.z)

    def steer(s, me, point, act, go, arrive=0.3):
        if not go:
            return
        d = point - me.pos
        if d.flat() < arrive:
            return
        want = math.atan2(d.y, d.x)
        rel = wrap(want - act.yaw)
        act.forward, act.strafe = math.cos(rel), math.sin(rel)

    DOT_GLANCE_R = 20.0          # u: a fresh radar dot this near ...
    DOT_GLANCE_OFF = math.radians(80)   # ... this far off the view (Demon sees 90 degrees each side) is glanced at
    DOT_GLANCE_FRESH = 0.7       # s: a dot at most this old
    DOT_GLANCE_S, DOT_GLANCE_EVERY = 0.7, 2.0   # s: a glance lasts this long, once this often for one man

    def dot_glance(s, now, me):
        """(Custom) Demon on foot, not carrying: a radar dot within DOT_GLANCE_R that its eyes do not have, outside its
        view: a quick look his way (DOT_GLANCE_S, at its whole turn speed, not held to the walk's cone; the walk goes on
        at full speed), so a man lining it up from behind comes into view and the fight on the way takes him
        (on_way_target). The owner's Gore Valley CTF, Nov 7: 11% of his hits on Demons came on their objective runs
        while they had him only as a radar dot. Where to look, or None."""
        if not profiles.demon_rules(s.p) or me.has_flag or me.vehicle not in (None, -1) or DEMON_RADAR:
            return None                     # (DEMON_RADAR: radar_threat in look_point instead)
        g = getattr(s, "glance", None)
        if g is not None and now < g[1]:
            b = s.per.beliefs.get(g[0])
            if b is not None and not b.seen:
                s.att = ["glance", f"#{g[0]} {b.source}", round(b.pos.x, 1), round(b.pos.y, 1)]
                s.aim.whip = 1.0
                return b.pos + Vec(0, 0, 0.35)
            s.glance = None
        nxt = s.__dict__.setdefault("glance_next", {})
        best = None
        for k, b in s.per.beliefs.items():
            if (not isinstance(k, int) or b.seen or b.source != "radar" or now - b.t > s.DOT_GLANCE_FRESH
                    or now < nxt.get(k, 0.0)):
                continue
            d = dist(me.pos, b.pos)
            off = abs(wrap(math.atan2(b.pos.y - me.pos.y, b.pos.x - me.pos.x) - me.yaw))
            if d <= s.DOT_GLANCE_R and off > s.DOT_GLANCE_OFF and (best is None or d < best[0]):
                best = (d, k, b)
        if best is None:
            return None
        _, k, b = best
        s.glance, nxt[k] = (k, now + s.DOT_GLANCE_S), now + s.DOT_GLANCE_EVERY
        s.note(f"radar: glance at #{k}")
        s.att = ["glance", f"#{k} radar", round(b.pos.x, 1), round(b.pos.y, 1)]
        s.aim.whip = 1.0
        return b.pos + Vec(0, 0, 0.35)

    def dot_corner(s, now, me, k, g):
        """(corner, way) for enemy k out of sight at g, from one walk down our way to him (man_appears' search):
        corner where he comes into view (the last point of it still in our sight, 2 u off or more; None: the way turns
        out of sight right by us, or there is none), way its length in u (None: no way to him found). Kept per man
        DOT_KEEP s while he moves under 1.5 u and we under 1 u (man_appears keeps one man only)."""
        cache = s.__dict__.setdefault("_dot_corner", {})
        c = cache.get(k)
        if c and now < c[1] and (g - c[0]).flat() < 1.5 and abs(g.z - c[0].z) < 1.0 and (me.pos - c[2]).flat() < 1.0:
            return c[3]
        if getattr(s, "_dot_spent", None) == now:
            # one new walk a tick (3-7 ms each on Forge World): the others keep their last answer a tick or two more
            return c[3] if c and now - c[1] < DOT_STALE else (None, None, None)
        s._dot_spent = now
        d = (g - me.pos).flat()
        far = min(d * 1.6 + 8.0, 50.0)
        T, last = s.T(), None
        try:
            pts = list(T.path_ahead(me.pos, g, n=int(far / 0.25), limit=d * 1.6 + 8.0) or ())
        except Exception:
            pts = []
        for q in pts[3::4]:
            if not T.los(me.pos, q):
                break
            last = q
        corner = last if last is not None and (last - me.pos).flat() >= 2.0 else None
        out = (corner, len(pts) * 0.25 if pts else None, pts[min(8, len(pts) - 1)] if pts else None)
        cache[k] = (g, now + DOT_KEEP, me.pos, out)
        return out

    def radar_threat(s, now, me, known, nav=None):
        """(custom, Nov 18) Demon, nobody in view and not shot at: the radar dot (or team callout) to watch, ranked by
        the map, as [att, where to look] or None. Of the DOT_RANKED nearest within DOT_THREAT_R under DOT_FRESH s old,
        where it guesses each is now: one with an open line to us first (looked at), else the one soonest into view on
        his walk at DOT_SPEED (dot_corner): round his corner (the corner looked at), or down a way that turns out of
        our sight right by us (down that way: "way"); with no way found, one within DOT_NEAR_R: the nav's way to him.
        More than DOT_IGNORE_S from view: left. The one watched keeps the eyes until another is DOT_SWITCH s sooner.
        Only what a person has: the dots, where they went, the map."""
        if not DEMON_RADAR or not profiles.demon_rules(s.p) or me.has_flag or me.vehicle not in (None, -1):
            return None
        dots = [(k, b) for k, b in known if isinstance(k, int) and not b.seen and b.source in ("radar", "team")
                and now - b.t < DOT_FRESH and dist(me.pos, b.pos) < DOT_THREAT_R]
        if not dots:
            s.dot_watch = None
            return None
        dots = sorted(dots, key=lambda kb: dist(me.pos, kb[1].pos))[:DOT_RANKED]
        T = s.T()
        ranked = []
        for k, b in dots:
            g = s.guess(now, me, k, b) or b.pos
            d = dist(me.pos, g)
            try:
                open_ = T.los(g, me.pos)
            except Exception:
                open_ = False
            if open_:
                ranked.append((0.0, d, k, "open", g + Vec(0.0, 0.0, 0.35)))
                continue
            corner, way, step = s.dot_corner(now, me, k, g)
            spot = s.dot_spot(me, g)          # (custom, Nov 19) a spot men shot from at people here, by him: watched
            if spot is not None:
                ts = dist(g, spot) / DOT_SPEED
                tc = max((way or 0.0) - dist(me.pos, corner), dist(g, corner)) / DOT_SPEED if corner is not None else None
                if tc is None or ts <= tc + DOT_SPOT_EDGE:
                    ranked.append((ts, d, k, "spot", spot))
                    continue
            if corner is not None:
                t = max((way or 0.0) - dist(me.pos, corner), dist(g, corner)) / DOT_SPEED   # his walk to it
                ranked.append((t, d, k, "corner", corner))
            elif way is not None:
                ranked.append((way / DOT_SPEED, d, k, "way", s.ahead(me, step)))      # out of sight right by us
            elif d < DOT_NEAR_R and nav is not None:
                ranked.append((d / DOT_SPEED, d, k, "way", s.ahead(me, nav(me.pos, g))))
        ranked = [r for r in ranked if r[0] <= DOT_IGNORE_S]
        if not ranked:
            s.dot_watch = None
            return None
        best = min(ranked, key=lambda r: (r[0], r[1]))
        cur = next((r for r in ranked if r[2] == getattr(s, "dot_watch", None)), None)
        if cur is not None and cur[0] <= best[0] + DOT_SWITCH:
            best = cur
        t, d, k, how, look = best
        s.dot_watch = k
        return [["radar", f"#{k} {how}", round(look.x, 1), round(look.y, 1)], look]

    # --- (custom, Nov 19) map memory: brain/lore.py, Legendary and up (profiles.map_memory)
    def lore(s):
        """The layout's map memory for Legendary and up; None for the rest (or MAP_MEMORY off)."""
        if not MAP_MEMORY or not profiles.map_memory(s.p):
            return None
        from . import lore
        return lore.book(s.map)

    def danger_lanes(s, me):
        """The lanes the most people died in on this layout, for the nav to go round when about as short (on foot)."""
        if me is None or not me.alive or me.vehicle not in (None, -1):
            return ()
        lb = s.lore()
        return lb.lanes() if lb is not None else ()

    def kill_check(s, now, snap):
        """The man this bot was fighting went down since the last tick (its kill or a teammate's): kill_seen (now, where
        he fell), for spawn_look. And the mode the spawns are kept by."""
        s.lore_mode = getattr(snap, "mode", None)
        was = getattr(s, "_fight_foe", None)
        me = snap.player(s.id)
        if was is not None and was[1] and me is not None and me.alive:
            p = snap.player(was[0])
            if p is not None and not p.alive:
                s.kill_seen = (now, was[2])
        kind, arg = s.goal
        p = snap.player(arg) if kind == "fight" and isinstance(arg, int) else None
        s._fight_foe = (arg, p.alive, p.pos) if p is not None else None
        s._mates_at = [q.pos for q in snap.players if me is not None and q.team == me.team and q.alive
                       and q.id != s.id] if s.kill_seen_recent(now) else []

    def kill_seen_recent(s, now):
        ks = getattr(s, "kill_seen", None)
        return ks is not None and now - ks[0] <= SPAWN_WATCH_S

    @staticmethod
    def _in_cone(me, q, toward):
        if toward is None:
            return True
        a = math.atan2(q.y - me.pos.y, q.x - me.pos.x) - math.atan2(toward.y - me.pos.y, toward.x - me.pos.x)
        return abs((a + math.pi) % (2 * math.pi) - math.pi) <= LOOK_CONE

    def spawn_look(s, now, me, toward=None):
        """After a kill (kill_seen, SPAWN_WATCH_S s), nobody known: the spawn spot in sight within SPAWN_WATCH_R where
        people come back most in this mode (walking: within LOOK_CONE of its way), held SPAWN_LOOK_HOLD s. None: none."""
        ks = getattr(s, "kill_seen", None)
        if ks is None or now - ks[0] > SPAWN_WATCH_S or me.has_flag or me.vehicle not in (None, -1):
            return None
        held = getattr(s, "_spawn_watch", None)
        if held is not None and now < held[1] and s._in_cone(me, held[0], toward):
            return held[0]
        if now < getattr(s, "_spawn_next", 0.0):
            return None
        lb = s.lore()
        if lb is None:
            return None
        T, e, best = s.T(), eye(me), None
        mates = getattr(s, "_mates_at", ())
        for spot, n in lb.spawn_spots(getattr(s, "lore_mode", None), getattr(s, "game_team", None), now)[:16]:
            d = dist(me.pos, spot)
            q = spot + Vec(0.0, 0.0, 0.62)
            if not 4.0 < d < SPAWN_WATCH_R or not s._in_cone(me, q, toward):
                continue
            if any(dist(m, spot) < SPAWN_MATE_R for m in mates):
                continue                                # (a teammate stands on it: nobody of theirs comes back there)
            score = n / max(d, 8.0)                     # come back there often, and near
            if (best is None or score > best[0]) and T.los(e, q):
                best = (score, q)
        if best is None:
            s._spawn_next = now + 0.3
            return None
        s._spawn_watch = (best[1], now + SPAWN_LOOK_HOLD)
        return best[1]

    def danger_look(s, now, me, toward=None):
        """Nobody known: the spot men shot from most when people died near here (Lore.shooters), in sight within
        DANGER_LOOK_R (walking: within LOOK_CONE of its way), DANGER_LOOK_S s, then the next; one checked is left
        DANGER_RECHECK s. None: none to check."""
        if me.has_flag or me.vehicle not in (None, -1):
            return None
        held = getattr(s, "_danger_watch", None)
        if held is not None and now < held[1] and s._in_cone(me, held[0], toward):
            return held[0]
        if now < getattr(s, "_danger_next", 0.0):
            return None
        lb = s.lore()
        if lb is None:
            return None
        checked = s.__dict__.setdefault("danger_checked", {})
        T, e = s.T(), eye(me)
        for spot, n in lb.shooters(me.pos)[:6]:
            key = (round(spot.x), round(spot.y), round(spot.z))
            q = spot + Vec(0.0, 0.0, 0.62)
            if now - checked.get(key, -99.0) < DANGER_RECHECK or not 3.0 < dist(me.pos, spot) < DANGER_LOOK_R:
                continue
            if s._in_cone(me, q, toward) and T.los(e, q):
                checked[key] = now
                s._danger_watch = (q, now + DANGER_LOOK_S)
                return q
        s._danger_next = now + 0.25
        return None

    def dot_spot(s, me, g):
        """A spot men shot from at people near us (Lore.shooters) within DOT_SPOT_R of a radar dot's guessed place g,
        with a line to us: where he would shoot from (radar_threat). None: none, or not Legendary and up."""
        lb = s.lore()
        if lb is None:
            return None
        T, e = s.T(), eye(me)
        for spot, n in lb.shooters(me.pos)[:6]:
            q = spot + Vec(0.0, 0.0, 0.62)
            if dist(g, spot) < DOT_SPOT_R and T.los(e, q):
                return q
        return None

    def look_point(s, me, point, nav=None, post=None):
        # look at the most recent threat it knows of: what it saw or what hit it, and a radar dot or a callout
        # for as long as its awareness keeps it in mind (Easy half a second, Normal about 2 s, Legendary 5 s);
        # one behind a wall: the way he would come, not the wall. At a post: out along its longest sightline.
        # Walking: down the path at eye height. It used to look at the destination (through the walls) at
        # floor height: live, Boardwalk, 27% of walking ticks faced 60+ degrees off the walk, 13% had a wall
        # within 1.5 units of the face, 9% looked 20+ degrees down
        now = getattr(s, "now", 0.0)
        if me.has_flag:
            # carrying (the core, a flag, the ball): no gun to answer a man with, so no watching, eyes on the way (live
            # Spire: the core carrier looked from a radar dot to its path and back across the spire top, its walk swung
            # with the view and went over the east edge; the core fell where no bot reached it, round lost)
            w = s.route[0][0] if getattr(s, "route", None) else (getattr(s, "wp", None) or point)
            s.att = ["path", None, round(w.x, 1), round(w.y, 1)]
            return s.ahead(me, w)
        gate = s.tele_watching(now)
        if gate is not None:                        # out of a teleporter, a chaser behind: where he would come out
            s.att = ["watch", "teleporter", round(gate.x, 1), round(gate.y, 1)]
            return gate + Vec(0, 0, 0.62)
        land = s.arrival(now, me)                   # a man on his way here by a launch: where he comes down (not over
        if land is not None and not any(b.source == "hit" and now - b.t < 1.5 for b in s.per.beliefs.values()):
            s.att = ["watch", "landing", round(land.x, 1), round(land.y, 1)]       # being shot at)
            return land + Vec(0, 0, 0.62)
        keep = 0.5 + 4.5 * s.p.aware
        # a man it saw with its own eyes stays in mind 3 s at least, Easy too: it does not plan, but it; Easy watched
        # him 0.5 s, then looked away (a hit, HIT_KEEP s at least: Easy's 0.5 s ran out before its turn to the shots
        # ended, so 22-33% of the first hits on it went unanswered, the player 6%) (a shot heard, HEARD_KEEP s at most:
        # a person glances at gunfire and walks on; watched as long as memory held, 5 s for Legendary, it looked 60 deg
        # and more off its way 14% of its walking time, 2.5 points of it at heard shots, the player 9.4%: live,
        # logs/tmp/look_off.py)
        known = [(k, b) for k, b in s.per.beliefs.items()
                 if now - b.t < (max(keep, EYES_KEEP) if b.source == "eyes" else max(keep, HIT_KEEP) if b.source == "hit"
                                 else min(keep, HEARD_KEEP) if b.source == "heard" else keep)]   # (a sighting watched as long
        walking = me.vel.flat() > 1.2
        if known:                                                                # as memory held it: 10 s)
            k, b = max(known, key=lambda kb: kb[1].t)
            kept = next(((kk, bb) for kk, bb in known if kk == getattr(s, "watch_key", None)), None)
            if kept is not None and kept[0] != k and now < getattr(s, "watch_hold", 0.0):
                k, b = kept           # (another man's gunfire a moment later: not a turn at every shot heard)
            elif k != getattr(s, "watch_key", None):
                s.watch_key, s.watch_hold = k, now + 1.0
            label = ["watch", f"#{k} {b.source}" if isinstance(k, int) else " ".join(map(str, k)),
                     round(b.pos.x, 1), round(b.pos.y, 1)]
            # shot at a moment ago: turn to where the shots come from, wall or not (the shooter sees us; our sight lines
            # are coarser than his). RapidLynx took five of the player's shots walking on, eyes on its path, to its
            # death
            hit = next(((kk, bb) for kk, bb in known if bb.source == "hit" and now - bb.t < 1.5), None)
            att = getattr(s.per, "attacker_id", None)
            if hit is None and att in s.per.beliefs and now - getattr(s.per, "attacker_t", -9.0) < 1.5:
                # the man hurting us, whatever refreshed his belief since (the radar took its "hit" mark and the next
                # radar dot took the look: a Heroic hit at 147.8 s watched #6 0.3 s, then #10 and #9 on its radar, and
                # walked on without a shot at #6; Powerhouse, 14-43% of first hits turned to and never answered)
                hit = (att, s.per.beliefs[att])
            if hit is not None:
                s.att = ["watch", f"#{hit[0]} hit", round(hit[1].pos.x, 1), round(hit[1].pos.y, 1)]
                s.aim.whip = max(s.p.aware, HIT_WHIP)   # a quick spin to it (Aim.step), not a walking turn
                return hit[1].pos
            # (custom, Nov 18) Demon, nobody in view: the radar dot the map says is the danger, held (radar_threat)
            rt = None if any(bb.seen for _, bb in known) else s.radar_threat(now, me, known, nav)
            if rt is not None:
                s.att = rt[0]
                s.aim.whip = 1.0
                return rt[1]
            if nav is None or s.T().los(eye(me), b.pos + Vec(0, 0, 0.35)):
                s.att = label
                return b.pos                          # in the open: on him
            # behind cover: pre-aim where he would come into view on his way to us, at any distance. Seen, shot by, on
            # radar, heard or called out alike. Walking, the look stays within LOOK_CONE of the way it goes; until only
            # glances, and only at men within 6 u
            # (Demon: where he would come out from where he got to, not from where he was: anticipate.predict)
            spot = s.man_appears(me, s.guess(now, me, k, b) if isinstance(k, int) else b.pos)
            if spot is not None:
                s.att = label
                return spot
            if dist(me.pos, b.pos) < 6.0:             # no way to him found near: the way he would come
                s.att = label
                return s.ahead(me, nav(me.pos, b.pos))
            # far, no way to him near us: look where we go
        ride = getattr(s, "lift_ride", None)
        cover = s.exit_cover(ride[1]) if ride is not None and s.p.tier != "novice" else None
        if cover is not None:
            # map brain INTER-LIFT-02 ("the attacker pre-fires the exit's cover when it arrives"): up a lift with nobody
            # known, on the cover a man waiting at its exit would hold (aimed, not fired at); Easy never plans
            s.att = ["watch", "lift exit", round(cover.x, 1), round(cover.y, 1)]
            return cover + Vec(0, 0, 0.62)
        settled = getattr(s, "loiter_pt", None) is None or (me.pos - s.loiter_pt).flat() < 1.0 or not walking
        if post is not None and (me.pos - post).flat() < 3.5 and settled:
            # (walking to the next spot at a post: down the walk, not sideways along a sightline: 65% of those
            # ticks faced 60+ degrees off the walk, Cyberdyne)
            s.att = ["post", None, round(post.x, 1), round(post.y, 1)]
            beliefs = list(s.per.beliefs.values()) if s.goal[0] == "retreat" else []
            # map brain MAP-10 ("the ANCHOR's default sightline covers the hottest"): else the team's hot zone (the
            # director's hot_spot: where it saw the enemy in the last 20 s), not a random open line
            return s.post_view(me, post, max(beliefs, key=lambda b: b.t).pos if beliefs else getattr(s, "hot_spot", None))
        w = s.route[0][0] if getattr(s, "route", None) else (getattr(s, "wp", None) or point)
        if nav is not None and not getattr(s, "route", None) and (w - me.pos).flat() < 2.0 and (w - point).flat() > 1.0:
            w = nav(w, point)              # at a corner: look into the turn, as a walker does
        if not (getattr(s, "planned_jump", False) or getattr(s, "route", None) or hasattr(getattr(s, "wp", None), "sx")):
            # (custom, Nov 19) Legendary and up, nobody known: after a kill the spawns he comes back at, else the spots
            # men shot from when people died here (brain/lore.py)
            toward = s.ahead(me, w) if walking else None
            sp, dg = s.spawn_look(now, me, toward), s.danger_look(now, me, toward)
            # (custom, Nov 22) Noble: where men came into view from here, as it has seen (noble_preaim), over the spots
            # men shot from
            learned = s.noble_preaim(now, me, toward) if sp is None and profiles.fixed_noble(s.p) else None
            for how, q in (("spawn", sp), ("learned", learned), ("danger", dg)):
                if q is not None:
                    s.att = ["watch", how, round(q.x, 1), round(q.y, 1)]
                    return q
        if s.p.aware > 0.5:
            # nothing known: a good player checks his flanks as he goes, a glance to one side then the other
            # every couple of seconds (most deaths in the sim were men never seen), only where there is room
            # to see (a corridor wall is no flank); Easy and Normal look where they walk
            if now >= getattr(s, "check_at", 0.0):
                s.check_at, s.check_until = now + s.rng.uniform(2.0, 4.0) / s.p.aware, now + 0.45
                s.check_side = -getattr(s, "check_side", 1)
            if now < s.check_until:
                h = s.ahead(me, w) - me.pos
                a = math.atan2(h.y, h.x) + s.check_side * 1.05   # (60 degrees: a check, not a turn away; 80 read
                                                                    # as walking blind)
                q = me.pos + Vec(math.cos(a), math.sin(a), 0) * 10.0 + Vec(0, 0, 0.27)
                if s.T().los(eye(me), eye(me) + Vec(math.cos(a), math.sin(a), 0) * 3.0):
                    s.att = ["flank", "left" if s.check_side > 0 else "right", round(q.x, 1), round(q.y, 1)]
                    return q
        # nobody known: pre-aim along the way it goes, the farthest point of the route still in sight, the corner it is
        # coming to, at head height; until then 8 u down the next waypoint at eye height, which looked past a corner
        # into its wall. Not on the way to a jump or along a person's recorded route (the walking way ahead turns from
        # them: it looks toward the landing), nor carrying an objective (Spire's core carrier, tools/test_invasion.py:
        # stalled under the spire top either way, and with this look it rode back up onto the top; a carrier's way is
        # drops and jumps)
        jumping = getattr(s, "planned_jump", False) or getattr(s, "route", None) or hasattr(getattr(s, "wp", None), "sx")
        lead = s.route_lead(me, point) if nav is not None and not jumping and not me.has_flag else None
        if lead is not None:
            s.att = ["path", "lead", round(lead.x, 1), round(lead.y, 1)]
            return lead
        s.att = ["path", None, round(w.x, 1), round(w.y, 1)]
        return s.ahead(me, w)

    def route_view(s, me, point, far, **way):
        """The farthest point of our way toward point still in sight from here, checked every unit up to far along it:
        where the way goes out of view (a corner, a doorway, a brow). None: no way there, or that point under 2 u off.
        way: Terrain.path_ahead's jump / human / safe / limit."""
        T, last = s.T(), None
        # (custom, Nov 23) the way's points worked out as they are checked (Terrain.path_steps), every 4th from the 4th
        # as before: the first out of sight ends it
        for k, q in enumerate(T.path_steps(me.pos, point, n=int(far / 0.25), **way)):
            if k % 4 != 3:
                continue
            if not T.los(me.pos, q):
                break
            last = q
        return last if last is not None and (last - me.pos).flat() >= 2.0 else None

    def man_appears(s, me, p):
        """Where a man at p, out of sight, would come into view on his way to us: the last point of our own way to him
        still in sight (his way to us, the other way round). Of men walking round to a bot from behind cover it had the
        aim on 64-75% the moment they came into view on Settlement, Construct and Boardwalk; straight at them through
        the wall 23-32%, the nearest edge of the cover 23-34% (logs/tmp/preaim_proto.py, tools/test_preaim_moves.py). A
        search round him out to about our distance, not the map (3-5 ms on Settlement and the player's Forge World
        layout): kept 0.5 s while he moves under 1.5 u and we under 1 u."""
        now = getattr(s, "now", 0.0)
        c = getattr(s, "_appear", None)
        if c and now < c[1] and (p - c[0]).flat() < 1.5 and abs(p.z - c[0].z) < 1.0 and (me.pos - c[2]).flat() < 1.0:
            return c[3]
        d = (p - me.pos).flat()
        out = s.route_view(me, p, min(d * 1.6 + 8.0, 50.0), limit=d * 1.6 + 8.0)
        s._appear = (p, now + 0.5, me.pos, out)
        return out

    def route_lead(s, me, point):
        """Where to pre-aim on the move with nobody known: the farthest point of our route toward point still in sight,
        up to 20 u on (the corner we are coming to: whoever is round it steps out there), at head height. Kept 0.4 s."""
        now = getattr(s, "now", 0.0)
        c = getattr(s, "_lead", None)
        if c and now < c[0] and (me.pos - c[1]).flat() < 0.75 and (c[2] - point).flat() < 1.0:
            return c[3]
        lead = s.route_view(me, point, 20.0, jump=s.nav_jumps(), human=True, safe=me.has_flag)
        out = Vec(lead.x, lead.y, lead.z + 0.27) if lead is not None else None
        s._lead = (now + 0.4, me.pos, point, out)
        return out

    def ahead(s, me, w):
        """An eye-level point 8 units on toward w, or along our walk when w is underfoot (aim.step aims 0.35
        above the point it is given: 0.27 more is the eye's 0.62)."""
        d = Vec(w.x - me.pos.x, w.y - me.pos.y, 0.0)
        if d.flat() < 0.5:
            d = Vec(me.vel.x, me.vel.y, 0.0) if me.vel.flat() > 0.3 else Vec(math.cos(me.yaw), math.sin(me.yaw), 0.0)
        return me.pos + d.norm() * 8.0 + Vec(0, 0, 0.27)

    def post_view(s, me, post, toward=None):
        """At a post: out along one of its most open sightlines (of 8 directions, the ones with at least 70%
        of the longest clear view), picked again every few seconds the way a camper turns his head. In cover
        (toward: where the threat was): the open side nearest him, the way he would come."""
        now = getattr(s, "now", 0.0)
        key = (round(post.x), round(post.y))
        if getattr(s, "view_key", None) != key or now > s.view_until:
            e = Vec(post.x, post.y, post.z + 0.62)
            views = []
            for k in range(8):
                a, clear = k * math.pi / 4, 0
                for r in (3, 6, 10, 15, 20, 30):
                    if not s.T().los(e, e + Vec(math.cos(a) * r, math.sin(a) * r, 0)):
                        break
                    clear = r
                views.append((clear, a))
            top = max(c for c, _ in views)
            s.view_key, s.view_until = key, now + s.rng.uniform(2.5, 6.0)
            ok = [a for c, a in views if c >= 0.7 * top]
            if toward is not None:
                ta = math.atan2(toward.y - post.y, toward.x - post.x)
                ok = [min((a for c, a in views if c >= 3), key=lambda a: abs(wrap(a - ta)), default=ok[0])]
            s.view_yaw = s.rng.choice(ok)
        return me.pos + Vec(math.cos(s.view_yaw), math.sin(s.view_yaw), 0) * 10.0 + Vec(0, 0, 0.27)

    def T(s):
        if getattr(s, "_terrain", None) is None:
            from .maps import terrain
            s._terrain = terrain(s.map)
        return s._terrain

    def feet(s, me):
        """Where its feet are: the position less the game's height over the floor (FEET_GAMES). The level-data probes
        measure from the floor: in Halo 4 the chest ray of clearance ran 0.78 u over the floor, over a Spartan's head
        (low walls, rails and crates unseen), and flat floor read as a step down (the edge guard off on 52% of
        Halo 4's walking ticks, ca_blood_cavern playtests, vs 7-17% in Halo 3 / Reach / Halo 2). s.feet_off: the
        simulator's bodies stand on the floor (brain/sim.py sets 0)."""
        off = getattr(s, "feet_off", None)
        if off is None:
            off = H2A_FEET if s.map["name"].startswith(FEET_GAMES) else 0.0
        return Vec(me.pos.x, me.pos.y, me.pos.z - off) if off else me.pos

    def air_heights(s, T):
        """(attack-run, travel) heights over the ground: people's flying on this map (rides.json) if learned, else the
        map's own shape (Terrain.air_levels): nothing to paint by hand."""
        return getattr(T, "air_heights", None) or T.air_levels()

    def air_terrain(s):
        """The map's terrain for a pilot (painted airspace, ground height), built once."""
        if getattr(s, "_terrain", None) is None:
            from .maps import terrain
            s._terrain = terrain(s.map)
        return s._terrain

    def cover_from(s, me, threats):
        """Cover from threats: the nearest LiDAR-painted spot (lidar_cover); for Demon, on a map or in a place with none,
        any nearby spot a short walk off that breaks every threat's line of sight (los_cover). (Custom: the owner's base
        Boneyard, Launch Station and Headlong had no painted cover, their LiDAR runs filed under map variants, so the
        losing-fight, recharge and regroup retreats never found any.) (Nov 18: Reach Mythic too, team_demon: its odds
        break-offs need a way out of sight there as Demon's do.)"""
        spot = s.lidar_cover(me, threats)
        if spot is None and threats and (profiles.demon_rules(s.p) or s.team_demon()):
            spot = s.los_cover(me, threats)
        return spot

    @optional_search(None)          # (custom, Nov 22: a capped search is not kept as "no cover")
    def los_cover(s, me, threats):
        """hidden_spot, kept LOS_COVER_KEEP s while we and the threats stay within a unit (cover_from runs in several
        of each decision's rules, and Demon decides every tick)."""
        now = getattr(s, "now", 0.0)
        key = (round(me.pos.x), round(me.pos.y), round(me.pos.z),
               tuple(sorted((round(t.x), round(t.y), round(t.z)) for t in threats)))
        c = getattr(s, "_los_cover", None)
        if c is not None and c[0] == key and now < c[1]:
            return c[2]
        try:
            spot = s.hidden_spot(me, threats)
        except Exception:
            spot = None
        s._los_cover = (key, now + LOS_COVER_KEEP, spot)
        return spot

    def lidar_cover(s, me, threats, every=False):
        """The nearest wall LiDAR painted (maps/<map>/lidar.json "cover": the floor in front of an
        upright wall, glass excluded) within 10 units that stands between us and every threat:
        the wall faces each of them and their line of sight to the spot is blocked. None if none.
        (Custom, Nov 8) every: all such spots of the nearest 30, nearest first (regroup_cover)."""
        if getattr(s, "_terrain", None) is None:
            from .maps import terrain
            s._terrain = terrain(s.map)
        T = s._terrain
        cs = getattr(T, "cover_spots", None)
        if cs is None or not len(cs):
            return [] if every else None
        import numpy as np
        d = np.hypot(cs[:, 0] - me.pos.x, cs[:, 1] - me.pos.y)
        near = np.nonzero((d < 10.0) & (np.abs(cs[:, 2] - me.pos.z) < 1.5))[0]
        found = []
        for k in near[np.argsort(d[near])][:30]:
            x, y, z, dx, dy = (float(v) for v in cs[k])
            spot = Vec(x, y, z)
            if all(((t.x - x) * dx + (t.y - y) * dy) > 0.3 * math.hypot(t.x - x, t.y - y) and not T.los(t, spot)
                   for t in threats):
                if not every:
                    return spot
                found.append(spot)
        return found if every else None

    def regroup_cover(s, me, threats, snap, reach_s):
        """(custom, Nov 8) A break-off's cover (Halo 4 Demon): of the LiDAR cover from them it reaches in reach_s s
        (ODDS_RUN), the one nearest a teammate on foot within REGROUP_MATE_R; none of those, or no teammate near, the
        nearest cover as before (cover_from). The owner's "Retreat toward teammates rather than to the nearest lone
        cover"."""
        mates = [p.pos for p in snap.players if p.alive and p.team == me.team and p.id != me.id
                 and p.vehicle in (None, -1) and dist(p.pos, me.pos) < REGROUP_MATE_R]
        if mates:
            spots = [c for c in s.lidar_cover(me, threats, every=True) if dist(me.pos, c) / ODDS_RUN < reach_s]
            if spots:
                return min(spots, key=lambda c: (min(dist(c, m) for m in mates), dist(me.pos, c)))
        return s.cover_from(me, threats)

    def away_from(s, me, threats):
        c = Vec(sum(t.x for t in threats) / len(threats), sum(t.y for t in threats) / len(threats), me.pos.z)
        return me.pos + (me.pos - c).norm() * 12

    def roam(s, me, now=None):
        """Where a bot with nothing to do wanders: a callout zone's centre, a new one within 3 u of it. (custom, Nov 13,
        the owner: "make easy actually move a lot and not stall so much") now given (on foot): one it made no headway to
        in ROAM_STALL_S (ROAM_STALL_D u) is given up ROAM_BAD_S, and a new one is ROAM_MIN_D u or more off (an Easy
        Camper stood 203 s on Spire, its way to a zone centre it could not reach starting where it stood)."""
        if now is not None:
            prog = getattr(s, "roam_prog", None)
            if prog is None or prog[2] != s.roam_point or (me.pos - prog[1]).flat() >= ROAM_STALL_D:
                s.roam_prog = (now, me.pos, s.roam_point)
            elif now - prog[0] > ROAM_STALL_S and s.roam_point is not None:
                s.__dict__.setdefault("roam_bad", {})[(round(s.roam_point.x), round(s.roam_point.y))] = now + ROAM_BAD_S
                s.note("roam: no headway, somewhere else")
                s.roam_point = None
        if s.roam_point is None or (me.pos - s.roam_point).flat() < 3:
            zones = s.map["zones"].zones
            bad = getattr(s, "roam_bad", {})
            pick = None
            if now is not None and s.easy_mover():
                # (custom, Nov 13) Easy wanders on to a neighbouring zone, ROAM_MIN_D-EASY_ROAM_NEAR u off, not the one
                # it came from: a steady walk round the map, not a random one across it (or onto a floor it cannot reach)
                last = getattr(s, "roam_last", None)
                near = [z.center for z in zones if ROAM_MIN_D <= (me.pos - z.center).flat() <= EASY_ROAM_NEAR
                        and bad.get((round(z.center.x), round(z.center.y)), 0.0) <= now
                        and (last is None or (z.center - last).flat() > 1.0)]
                if near:
                    pick = s.rng.choice(near)
                s.roam_last = s.roam_point
            for _ in range(0 if pick is not None else 8):
                c = s.rng.choice(zones).center
                if (me.pos - c).flat() >= ROAM_MIN_D and bad.get((round(c.x), round(c.y)), 0.0) <= (now or 0.0):
                    pick = c
                    break
            s.roam_point = pick if pick is not None else s.rng.choice(zones).center
            s.roam_prog = None
        return s.roam_point
