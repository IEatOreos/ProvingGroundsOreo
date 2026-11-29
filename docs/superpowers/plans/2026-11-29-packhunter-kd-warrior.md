# Packhunter and KD Warrior Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** add two play layers for Mythic, Demon and Noble bots:
- **Packhunter** groups up with the owner or another top bot.
- **KD Warrior** plays for its own stats.

**Architecture:**
- A new `Profile.squad_style` field is rolled when a bot joins (`tools/live_bots.py`).
- The director turns the layer into orders:
  - Packhunter gets an escort order with the leader as its target.
  - KD Warrior gets a "mid" post at a hot spot.
- Bot-side gates limit KD Warrior's vehicles (`may_drive`, `seat_ok`) and make it hold its post in every mode (`slayer_post`).

**Tech Stack:** Python 3 (python\python.exe), unittest.

**Spec:** docs/superpowers/specs/2026-11-29-packhunter-kd-warrior-design.md

## Global Constraints
- Only Mythic, Demon and Noble get a layer (`profiles.demon_rules(prof)` and `prof.extra is None`).
- Clan members are always "packhunter". Others roll: 0.8 "packhunter", 0.2 "kd_warrior".
- `PACK_R = 25.0` u to join, `SQUAD_KEEP_R` (40) to stay. A group is the leader plus at most 2 followers.
- Do not change aim, turn rates, protected precision, Banshee miss rates or lower tiers.
- The owner's gamertag lives in `user/pack_leader.txt`, which is gitignored and never committed. Without it, any person on the team can lead.
- Commit only my own hunks. Other sessions' uncommitted edits in bot.py and director.py stay out.

## Review Focus
- Two Packhunters spawn next to each other: neither may follow the other in a loop (a follower is never a leader).
- The leader dies mid-walk: on the next pass the follower drops the group and plays its job (or joins a new leader).
- FFA: a Packhunter has no team, so it plays its normal style. A KD Warrior still holds hot spots.
- A KD Warrior is never given runner, defender, blitz, backup or infantry-patrol jobs. Only a nearby carrier escort.
- A KD Warrior is offered a Warthog's gun or a Mongoose: it refuses. The Gauss gun and a Scorpion are allowed.

---

### Task 1: The layer roll (`brain/profiles.py`, `tools/live_bots.py`)
- [ ] Test `tools/test_squad_styles.py`:
  - roll on Demon/Noble/Mythic gives a value in {"packhunter", "kd_warrior"};
  - a clan member is always "packhunter";
  - Legendary, Heroic and Scaling give None;
  - 1000 rolls without a clan give about 80% packhunter.
- [ ] In profiles:
  - `PACKHUNTER, KD_WARRIOR = "packhunter", "kd_warrior"` and `PACK_SHARE = 0.8`;
  - a `squad_style: str = None` field on Profile;
  - `roll_squad_style(prof, clan, rng) -> Profile`, `packhunter(prof)` and `kd_warrior(prof)`;
  - `kd_vehicle_ok(kind, seat) -> bool`: True only for the scorpion driver and the gauss gunner;
  - `gunner_priority` gives -1 for KD.
- [ ] In live_bots: after `make_profile`, `prof = profiles.roll_squad_style(prof, looks.clan_of(me.name), rng)`. Each director gets `d.ffa = o.ffa` and `d.pack_leader` (read from `user/pack_leader.txt`).

### Task 2: Packhunter (`brain/director.py`)
- [ ] Test `tools/test_packhunter.py`:
  - joins the nearest leader within 25 u (the owner, or a top bot that isn't following anyone);
  - at most 2 followers;
  - no loop between followers;
  - drops when the leader dies or is more than 40 u away;
  - nothing in FFA;
  - named owner only when `pack_leader` is set;
  - a "pack" event on joining.
- [ ] `Director.pack_groups(now, snap, free) -> list[Bot]`: sets escort orders and returns the followers. It is called in `assign_roles` before the slot loop, and its followers are taken out of `free`.
- [ ] `demon_pairs` skips bots with a layer. `ctf_squads` counts pack followers toward a leader's cap of 3.

### Task 3: KD Warrior (`brain/director.py`, `brain/bot.py`)
- [ ] Test `tools/test_kd_warrior.py`:
  - holds a hot spot from `positions()` with a "mid" order;
  - picks another spot after dying within 8 u of its spot;
  - escorts a carrier of ours within 20 u;
  - is not in `blitz_team`;
  - gets the sniper fetch first;
  - its vehicle gates hold (Bot.may_drive / seat_ok);
  - `slayer_post` returns its post in CTF.
- [ ] `Director.kd_orders(now, snap, free) -> list[Bot]`: called next to `pack_groups`.
- [ ] Exclude KD in `blitz_team`, `backup_orders`, `infantry_patrol_orders` and `pair_orders`.
- [ ] In `power_runs`: KD goes first for "sniper" and "focus_rifle" (focus_rifle for KD only).
- [ ] In bot.py:
  - `may_drive` / `seat_ok` use `kd_vehicle_ok`;
  - the Wheelman-style self pick finds a free Scorpion within WHEEL_SEEK_R;
  - `slayer_post` works for KD in every mode.

### Task 4: Suite, changelog, commit
- [ ] Run `python\python.exe -m unittest discover -s tools -p "test_*.py"`. Expected: only the 2 known test_layout_lifts failures.
- [ ] Run an import check on brain/ and tools/live_bots.py.
- [ ] Write a CUSTOM_CHANGELOG.md entry.
- [ ] Commit from a temp index with only my hunks.
