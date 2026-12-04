# Surviving on foot in Halo Reach: the owner's guide (for Experimental's runner)

Written 2026-12-04 from the owner's answers, after hunting the first runner build on Asylum
(`logs/trace_reach_forge_halo_20261204-155440`): three kills in 2.5 minutes, "They have zero clue how to survive".
His words are quoted; the "Runner" line under each rule is how `brain/experimental_runner.py` should do it.

What the first build did wrong, measured: it moved 11-31 u in a 40 s life, crouched 75-90% of the time, and once sat
within a metre of the same spot for 20 s with him 4 u away. Its spot picker looked only at the 40 cover spots nearest it
(Asylum has 1,200+ within 22 u, so every pick was 2-4 u away), and it crouched whenever it was by its spot.

## 1. The goal: distance, then full shields

- "If there is plenty of cover, I try to distance my self long enough to get full health."
- Crouch walking keeps you off the radar, but "I only do that if cover is scarce".
- Runner: when spotted, run for real distance (spots 10-25 u off, not the nearest wall); stop only once out of his
  line and far enough to recharge. Crouch-walk only when the cover near it is thin and he is close but has not seen it.

## 2. The map: move through the levels

- Asylum "is really about being able to move quickly through the levels. change elevation, drop a floor, run to loads
  of cover".
- "find an area I can traverse quickly and cause the person chasing to have to make hard decisions."
- Runner: prefer escapes that change floors (a drop, a ramp, a lift) and areas with lots of cover and several ways in
  and out; score a hiding area by how many exits it has.

## 3. Spotted

- At range: "I just wait for them to recoup, if he cant see me on radar ill usually try to crouch walk away from them to
  reposition, but if they get too close ill run across the map while using cover."
- Up close: "If I am near a corner I usually just corner it, try to get distance away and put space between us." In a
  long hall where line of sight cannot be broken, that is the worst place to be.
- While running: "just weave in between cover, hiding behind new walls where they cant see me."
- "keep my head aimed down at the ground when my back is to them so they cant get a headshot."
- Runner: the first move is round the nearest corner that breaks his line; then on to cover after cover, each new wall
  hiding it from where he is now. Looking down while its back is to him. No long straight lanes.

## 4. Losing the chaser

- "If Im on a second story ill back off from the ledge into cover, and see if he decides to come up, if he does ill drop
  out and retreat from a new entrance."
- Runner: on a raised floor, back away from the edge into cover; if he comes up after it, leave by another way (a drop
  or the other ramp), never the way he is coming.

## 5. Recovering shields: read his radar dot

- "Radar. I just listen or watch for grenades, if he doesnt throw and doesnt push on the radar I stay put until my
  shields go up."
- "as soon as I see the dot push me I decide on which way theyre coming from and I track it while I retreat. Trying to
  take any path where that dot wont be able to have a LOS on me."
- Runner: hiding and recharging, it watches his dot. If the dot holds or moves away, it stays put. If the dot comes
  toward it, it reads the direction and leaves by a route he will have no line on (the route judged against where he is
  heading, not where he was).

## 6. Grenades

- "Usually throw a gernade between me and the pursuer to slow them down while i Run."
- Armor lock "is really only good against grenades".
- Runner (if allowed: it never shoots, grenades are the owner's call): one grenade on the ground between it and him as it
  breaks his line. Armor lock only when a grenade lands by it.

## 7. Armor abilities

- Sprint: "just turning and sprinting as far away as possible (My personal favorite)". Evade: "same as sprint".
- Camo: "picking a corner in the vicinity after breaking LOS and waiting it out."
- Hologram: "send it towards their general direction when they chase and you can continue to retreat will make them second
  guess or stutter."
- Jetpack: "useful to get elevation to a new floor so you can make them take a longer route if theyre not using one".
- Armor lock: grenades only.
- Runner: sprint (or evade) the moment it is spotted, away; camo only after it has broken his line, in a corner near it,
  then still; hologram sent at him while it keeps running; jetpack up to a new floor; armor lock only for a grenade.

## 8. What gets a runner killed (the owner punishes these)

- "Slow movement."
- "obvious location like knowing that I just seen him step behind that rock and im almost 100% sure they are still there."
- "No grenade use, no good routing, Paths are easy to read, easy to follow."
- "They dont use radar to counter play me."
- (In a normal game: "They dont fight back"; the runner does not fight, by the owner's choice for this test.)
- Runner: never stay where he last saw it go (a spot he saw it reach is not a hiding place for long); no route he can read
  (vary its routes and its hiding places: what it learned plus noise); always read his dot.

## 9. With teammates (later, not the 1v1 test)

- Spawn and retreat "towards my team so they can deal with him"; crouch-walk and "try to get a melee off to let a
  teammate clean up the kill".
