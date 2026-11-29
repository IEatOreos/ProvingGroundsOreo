# Packhunter and KD Warrior: design (Nov 29)

## Intent
Two new play styles for the top bots (Mythic, Demon, Noble). The owner wants them to play like real players:
- **Packhunter** roams in a group with the owner or with another top bot.
- **KD Warrior** plays only for its own stats.

Owner's words:
- "a personality for a noble or demon bot where like to roam together or follow another bot of the same difficulty, or me"
- "a KD personality where they only go to hotspots and stay there"
- "Just a player playing for their stats"

## Who gets which
- Only Mythic, Demon and Noble. Every one of them gets one of the two.
- A bot with a clan tag (`looks.clan_of(name)` is not empty) is always Packhunter.
- A bot without a clan rolls once when it joins: Packhunter 80%, KD Warrior 20%.
- The two are a layer on top of the bot's current style (Rusher, Flanker, ...), not a replacement:
  - The current style still sets its trait numbers and how it fights.
  - The new layer decides where it goes.
  - The layer is stored as a new `Profile.squad_style` field: None, "packhunter" or "kd_warrior".
- Aim is untouched. The protected head and turret precision does not change. Scaling and every lower tier are never given a layer.

## Packhunter
- **The call off spawn.** Each time it spawns, it looks for a leader within `PACK_R` (25 u) on its team:
  - the owner, or
  - a Mythic, Demon or Noble who is not following anyone itself (so two bots never follow each other in a loop).
  - The nearest one wins.
  - If nobody is in range, it plays its normal job and checks again every role pass (2 s) until it joins someone.
  - The call is logged in the team's events.
- **Following.** It takes the existing escort job (`Order("escort", point, target=leader)`). A group is the leader plus at most 2 followers (cap 3).
- **Leaving the group:**
  - when it dies (it calls again at its next spawn);
  - when the leader dies (it calls again on the next pass);
  - when it ends up farther than `SQUAD_KEEP_R` (40 u) from the leader.
- **It still does its own jobs:** it carries a flag it picked up, keeps its vehicle seat, and does objective work it was given as the carrier.
- **Modes:** every team mode. In FFA it has no team and plays its normal style.
- **It replaces the Team Slayer Demon pairs** (`Director.demon_pairs` / `pair_orders`):
  - A Packhunter is never paired; it uses its group instead.
  - A KD Warrior is never paired either.
  - With every top bot now holding one of the two layers, no pairs are left. Legendaries play their own job, as they did before the pairs existed. (My call.)
- **CTF squads** (`ctf_squads`) still run. A Packhunter that is already in a group is skipped there.

## KD Warrior
- **Sniper first.** If a sniper is on the map that no one holds and that isn't already claimed, it goes to get it first:
  - Reach counts the Sniper Rifle and the Focus Rifle.
  - If the sniper is held or claimed, it skips it.
- **Then a hot spot.** It goes to a hot spot from `positions.json` (the scored power positions and the owner's LiDAR Edit spots) and holds it. It fights from there.
- **After a death:**
  - if it died at its spot, it picks a different hot spot;
  - otherwise it goes back to the same one.
  - (The owner: "We can try that".)
- **Vehicles:**
  - It is first in line for the Gauss Warthog's gunner seat.
  - It goes for a free Scorpion.
  - It never gets into any other vehicle: no driver, gunner or passenger calls, no lift calls.
  - The Demon vehicle bans do not get in the way: a Demon may drive the Scorpion and take the Gauss gun.
- **Objective modes:**
  - The most it does is escort a carrier.
  - It is never made runner, defender or bomb carrier.
  - It is never sent on a flag run, a bomb run or a hill push.
- **In FFA** it plays the same way (sniper, then hot spots).

## Who "the owner" is
A snapshot does not mark which person is the owner.
- A local setting `pack_leader=<gamertag>` (in botcore.ini, never committed) names him.
- Without that setting, any person on the bot's team counts.
- (My call. The owner said "Just me".)

## Approaches considered
1. **New styles beside Rusher and the others** (like Wheelman). A bot would then lose its current style. The owner chose a layer instead.
2. **A layer on top of the current style.** Chosen: the traits stay, and only where the bot goes changes.
3. **Run it all inside the existing squad and pair passes.** Rejected: those passes only run in CTF and Team Slayer, and this needs every team mode.

## Left to the builder
- Where the spawn call hooks in: the director already sees a bot respawn in its role pass.
- How the sniper claim and the hot-spot pick fit into the existing `fetch` (power run) and post code.
- Test layout, following the `tools/test_ctf_squads.py` pattern.

## Not in this change
- No Packhunter or KD Warrior choice on the BOTS panel yet. The layer is rolled automatically.
- No change to aim, turn speed, the Banshee miss rates or any lower tier.
