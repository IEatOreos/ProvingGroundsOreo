"""(custom, Dec 3, owner) Experimental: a new difficulty with "all the same baselines as noble difficulty", trained from
its live matches against Noble. Noble's profile under its own label; Noble's rules (fixed_noble); its own gate
(fixed_experimental); in the BOTS panel and botcore as difficulty 11, tier 10; a match with one leaves Noble's learned
files unwritten (tools/live_bots.py: noble.SAVE)."""
import os
import random
import re
import sys
import unittest
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from brain import profiles, odds  # noqa: E402
from brain.profiles import make_profile  # noqa: E402
import botctl  # noqa: E402


class ProfileTests(unittest.TestCase):
    def test_noble_baseline(self):
        for style in ("rusher", "camper", "flanker", "sniper"):
            exp = asdict(make_profile("experimental", style, random.Random(5)))
            nob = asdict(make_profile("noble", style, random.Random(5)))
            self.assertEqual(exp.pop("label"), "experimental")
            self.assertEqual(nob.pop("label"), "noble")
            self.assertEqual(exp, nob)

    def test_gates(self):
        exp = make_profile("experimental", "rusher", random.Random(1))
        nob = make_profile("noble", "rusher", random.Random(1))
        dem = make_profile("demon", "rusher", random.Random(1))
        self.assertTrue(profiles.fixed_noble(exp) and profiles.fixed_demon(exp) and profiles.demon_rules(exp))
        self.assertTrue(profiles.fixed_experimental(exp))
        self.assertFalse(profiles.fixed_experimental(nob))
        self.assertFalse(profiles.fixed_experimental(dem))
        self.assertEqual(odds.REACH_ACC["experimental"], odds.REACH_ACC["noble"])
        self.assertEqual(odds.OWN_ACC["experimental"], odds.OWN_ACC["noble"])


class SquadStyleTests(unittest.TestCase):
    def test_rolls_as_noble(self):
        # (Dec 3, owner: Packhunter was off for Experimental ("I forgot its trying to follow me around"); after a 4v4 its
        # bots lost holding spots alone: "add pack hunter back into experimental")
        rng = random.Random(4)
        for tier in ("experimental", "noble"):
            got = {profiles.roll_squad_style(make_profile(tier, "rusher", rng), "", rng).squad_style for _ in range(60)}
            self.assertEqual(got, {profiles.PACKHUNTER, profiles.KD_WARRIOR}, tier)

    def test_its_packhunters_follow_bots_never_people(self):
        sys.path.insert(0, str(ROOT / "tools"))
        from test_squad_styles import director, prof
        from brain.core import Vec
        exp, noble = prof("experimental", profiles.PACKHUNTER), prof("noble", profiles.PACKHUNTER)
        d, snap = director([(1, exp, Vec(0, 0, 0))], people=[(51, "Owner", Vec(2, 0, 0))], pack_leader="owner")
        d.pack_groups(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {})                                  # (the owner beside it: no leader)
        d, snap = director([(1, exp, Vec(0, 0, 0)), (2, prof("experimental"), Vec(8, 0, 0))],
                           people=[(51, "Owner", Vec(2, 0, 0))], pack_leader="owner")
        d.pack_groups(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {1: 2})                              # (a bot teammate, though he is nearer)
        d, snap = director([(1, noble, Vec(0, 0, 0))], people=[(51, "Owner", Vec(2, 0, 0))], pack_leader="owner")
        d.pack_groups(10.0, snap, list(d.bots.values()))
        self.assertEqual(d.packs, {1: 51})                             # (Noble still runs with him)


class NativeTests(unittest.TestCase):
    def test_panel_and_launch(self):
        panel = (ROOT / "native" / "bots_panel.cpp").read_text(encoding="utf-8", errors="replace")
        header = (ROOT / "native" / "bots_panel.h").read_text(encoding="utf-8", errors="replace")
        core = (ROOT / "native" / "botcore.cpp").read_text(encoding="utf-8", errors="replace")
        self.assertIn("#define HB_TIER_EXPERIMENTAL 10", header)
        keys = re.findall(r'"([^"]*)"', re.search(r"TIER_KEY\[HB_TIERS\]\s*=\s*\{([^}]*)\}", panel).group(1))
        self.assertEqual(keys[10], "experimental")
        self.assertEqual(tuple(keys), botctl.TIER_KEYS)
        self.assertEqual(botctl.DIFFICULTY_TIERS[11], "experimental")
        tiers = re.findall(r'"([^"]*)"', re.search(r"TIERS\[12\]\s*=\s*\{([^}]*)\}", core).group(1))
        self.assertEqual(tiers[11], "experimental")
        self.assertIn("v % 12", core)
        self.assertIn("d == 11 ? HB_TIER_EXPERIMENTAL", panel)
        self.assertIn("tier == HB_TIER_EXPERIMENTAL ? 11u", panel)
        self.assertNotIn("<= 10 ?", panel)
        for name in ("TIER_NAME", "TIER_COL", "TIER_ABOUT"):          # every per-tier table has its row (no zero fill)
            body = re.search(name + r"\[HB_TIERS\]\s*=\s*\{(.*?)\};", panel, re.S).group(1)
            self.assertIn("Experimental" if name == "TIER_NAME" else "EXPER_", body, name)


class FreezeTests(unittest.TestCase):
    def test_live_match_reads_only(self):
        src = (ROOT / "tools" / "live_bots.py").read_text(encoding="utf-8")
        self.assertIn('if "experimental" in [b.get("tier") for b in panel] + o.tier.split(","):', src)
        self.assertIn("noble_mod.SAVE = False", src)

    def test_save_off_writes_nothing(self):
        from brain import noble
        was = noble.SAVE
        try:
            noble.SAVE = False
            self.assertFalse(noble._write("never_written_experimental_test.json", {"x": 1}))
        finally:
            noble.SAVE = was
        self.assertFalse(os.path.exists(os.path.join(noble.STORE_DIR, "never_written_experimental_test.json")))


if __name__ == "__main__":
    unittest.main()
