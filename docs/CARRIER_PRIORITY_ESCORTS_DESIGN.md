# Carrier priority, carry escorts and pack-leader escorts (design, 2026-12-02)

Status: agreed with the owner in chat, Dec 2. Built in the same change; untested in game.

## Why

The owner: "Too many good bots are dying relatively quickly because they carry the bomb and dont drop it in time."
And: "if the enemy flag is pulled and your teammate is carrying it or dies with it, majority of the team becomes
runners or escorts." And: "if a bot has the pack trait, and one is the leader, make the leader an escort or runner so
theyll follow".

## 1. Carrier priority (CTF flag, Assault bomb, Invasion core / Breakpoint bomb, Stockpile flag)

`profiles.carry_priority(prof)`, lowest carries first:

| Difficulty | Priority |
|---|---|
| Normal | 0 |
| Heroic, Tactician, Blind, Scaling | 1 |
| Legendary | 2 |
| Mythic | 3 |
| Demon, Noble | 4 |
| Easy | None: plays for itself, never yields and is never yielded to |

**Director** (`assign_roles`, slot fit `"carry"`): the runner slots on an objective to pick up (their CTF flag not
carried, Assault/Stockpile loose items, Invasion phase 3 core) go first to bots within `CARRY_R` (20 u, the owner's
pick) of it, the lowest carry priority first, then the nearest. Out of range: today's cost (distance, role, objective).

**Bot** (`Bot.carry_yield`): a bot does not take a loose flag, bomb or core (no Use on it, no standing on it, no grab
bonus) while a teammate bot with a lower carry priority is alive, on foot, not carrying and within `CARRY_R` of it. It
yields `CARRY_YIELD_S` (6 s) at most per pickup, so the objective never lies on the ground waiting. Reach takes the
CTF flag with Use, so a yielding bot standing on it does not pick it up.

Unchanged: a carrier keeps what it carries (no hand-offs), the drop rules (Assault any hit, CTF/Stockpile when
dying, Invasion none), returning our own dropped flag or core.

## 2. Carry escorts (CTF)

"Majority" = more than half of our living team, people included (8 -> 5).

- **We carry their flag** (not a standoff): escorts = majority - 1 (the carrier counts), at least what it was before
  (3 with six or more bots). The screen behind him and the pushers ahead stay.
- **Their flag dropped** (our carrier died with it): runners + escorts = majority, at least today's 2 escorts.
- **Unchanged** (the owner, #3): the standoff (both flags out: everyone but one escort gets ours back), the hold-spot
  guard, all in, the one defender at +2, the hunters on our flag.
- **Who escorts** (the owner, #4): these escort slots (and the home-flag run's) prefer stronger bots: fit
  `"high_tier"`, today's cost less 0.15 per carry priority step (Demon about 18 u of distance ahead of Normal).

## 3. Pack leaders escort

In those carry and dropped escort slots a bot that leads a Packhunter group (`Director.packs` values) is picked first,
so its followers (escorts of the leader, `pack_groups`) come along to the carrier or the flag.

## Tests

tools/test_carrier_priority.py: the priority table, the director's carry slot (in range lowest tier, out of range
nearest), the bot's yield (lower mate in range, Easy, a person, the 6 s cap), the escort counts for 4/6/8 carrying and
dropped, the standoff unchanged, the strong-bot and pack-leader escort picks.
