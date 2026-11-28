"""(custom, Nov 28, the owner: "when I load up my lidar simulator of tempest. Its not showing my paths. I though it was
saving everytime I play?" ... "Yes, add that") The LiDAR Simulator's "Your saved paths" layer (Y): the floor a person
walked in matches (the map's match scan, lidar.json: people's floor, crouch floor and air paths), faint under the bots'
scan, only in the simulator, never the simulator's own scan shown as yours."""
import json
import os
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
PAGE = (ROOT / "tools" / "lidar_view.html").read_text(encoding="utf-8")


class PageTests(unittest.TestCase):
    def test_the_layer_button_key_and_legend(self):
        for needle in ('id="b-mine"', 'aria-keyshortcuts="Y" hidden', 'data-layer="mine"', 'y: "mine"',
                       '"drive", "mine"]', "mine: false"):
            self.assertIn(needle, PAGE)

    def test_loaded_only_in_the_simulator_from_the_match_scan(self):
        self.assertIn('if (mode === "sim" && !browsing) loadMine(d.map);', PAGE)
        body = PAGE[PAGE.index("async function loadMine"):PAGE.index("function saveLast")]
        self.assertIn('"&src=scan"', body)
        self.assertIn('if (d.src !== "scan") return;', body)       # (the server falls back to the sim's scan)
        for kind in ("KIND_HUMAN", "KIND_CROUCH", "KIND_AIR"):
            self.assertIn(kind, body)
        for kind in ("KIND_BOT", "KIND_SPREAD", "KIND_WALL"):
            self.assertNotIn(kind, body)

    def test_drawn_faint_under_the_scan(self):
        draw = PAGE[PAGE.index("if (show.mine) {"):]
        draw = draw[:draw.index("if (show.old)")]
        self.assertIn("mine.floor", draw)
        self.assertIn("0.35]", draw)


class ServerTests(unittest.TestCase):
    """The simulator's /map with src=scan: the map's match scan, marked "scan" (a map with level data needed)."""

    def test_match_scan_for_the_sim_map(self):
        import lidar
        def has_floor(n):          # (a match scan with walked floor: with jumps only the server shows the sim's)
            p = ROOT / "maps" / n / "lidar.json"
            return lidar.map_ok(n) and p.exists() and p.stat().st_size > 50000 and json.load(open(p)).get("walk")
        name = next((n for n in sorted(os.listdir(ROOT / "maps")) if has_floor(n)), None)
        if name is None:
            self.skipTest("no map with level data and a match scan here")
        with tempfile.TemporaryDirectory() as td:
            hub = lidar.Hub(lidar.Recorder(name, count_run=False, path=os.path.join(td, "sim.json")), "sim")
            srv = None
            for port in range(58300, 58320):
                srv = lidar.serve(hub, port)
                if srv is not None:
                    break
            self.assertIsNotNone(srv)
            try:
                url = f"http://127.0.0.1:{port}/map?name={name}&src=scan"
                d = json.loads(urllib.request.urlopen(url, timeout=10).read())
            finally:
                srv.shutdown()
                srv.server_close()
        self.assertEqual(d["src"], "scan")
        stored = json.load(open(ROOT / "maps" / name / "lidar.json"))
        self.assertEqual(len(d["walk"]), len(stored.get("walk", [])))


if __name__ == "__main__":
    unittest.main()
