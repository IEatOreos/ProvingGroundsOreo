"""(custom, Nov 28) Reach map variants' vehicle names (brain/mvar.py read, maps/_shapes/reach_palettes.json) against the
base maps' own placements (maps/<map>/objects.json). Live Breakneck 20261128-224741: the Banshee of MCC's built-in
headlong_default_031 read "revenant" (palette entries 55 and 58 swapped), so the bots drove it as a Revenant and its
pilots never flew or bombed. Skipped where MCC or the palette export (game-derived, not in Git) is missing."""
import json
import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import mvar                                      # noqa: E402

ON_SPOT = 0.5      # u: a variant vehicle this near a base placement is that placement's vehicle


def built_in():
    try:
        return [p for p in mvar.library() if os.path.basename(os.path.dirname(p)).endswith("map_variants")]
    except Exception:
        return []


@unittest.skipUnless(os.path.exists(mvar.PALETTES) and built_in(), "no MCC or palette export here")
class VariantVehicles(unittest.TestCase):
    def test_vehicles_on_the_base_spots_keep_their_names(self):
        wrong, checked = [], 0
        for p in built_in():
            try:
                v = mvar.read(p)
            except Exception:
                continue
            f = ROOT / "maps" / str(v.get("map")) / "objects.json"
            pal = mvar.palette(v["map_id"])
            if not v.get("map") or not f.exists() or not pal:
                continue
            base = json.loads(f.read_text(encoding="utf-8")).get("vehicles", [])
            for o in v["objects"]:
                fi = o.get("folder")
                if fi is None or not o.get("pos") or not o.get("name") or fi >= len(pal["folders"]) \
                        or pal["folders"][fi].get("palette") != "ff_vehicles":
                    continue
                near = [b for b in base if math.dist(b["pos"], o["pos"]) < ON_SPOT]
                if near:
                    checked += 1
                    if near[0]["item"] != o["name"]:
                        wrong.append((os.path.basename(p), fi, o["name"], near[0]["item"]))
        self.assertGreater(checked, 0)
        self.assertEqual(wrong, [])

    def test_breakneck_banshee(self):
        p = [x for x in built_in() if x.endswith("headlong_default_031.mvar")]
        if not p:
            self.skipTest("no Breakneck here")
        names = sorted(o["name"] for o in mvar.read(p[0])["objects"] if o.get("folder") in range(55, 63))
        self.assertEqual(names, ["banshee", "ghost", "ghost", "warthog", "warthog"])


if __name__ == "__main__":
    unittest.main()
