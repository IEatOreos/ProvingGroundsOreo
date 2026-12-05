"""(custom, Dec 5) The view carried along its man between brain passes: botcore's carry (native/shared.h hb_carry_tick,
built and run from native/test_aim_carry.cpp with Visual Studio's C++ tools; skipped without them), the brain's note of
whom its view tracks (brain/bot.py Aim.note / track_for), and what tools/live_bots.py and botctl send (aim_track,
track_word)."""
import os
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from brain import profiles  # noqa: E402
from brain.bot import AIM_TRACK_R, Aim  # noqa: E402
from brain.core import Vec, angles_to, eye  # noqa: E402
import botctl  # noqa: E402
import live_bots  # noqa: E402


def vcvars():
    vswhere = os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if not os.path.exists(vswhere):
        return None
    out = subprocess.run([vswhere, "-latest", "-products", "*", "-requires",
                          "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                         capture_output=True, text=True).stdout.strip()
    bat = os.path.join(out, "VC", "Auxiliary", "Build", "vcvars64.bat") if out else ""
    return bat if bat and os.path.exists(bat) else None


class NativeCarry(unittest.TestCase):
    def test_carry_cpp(self):
        bat = vcvars()
        if bat is None:
            self.skipTest("Visual Studio's C++ tools not found")
        native = os.path.normpath(os.path.join(ROOT, "native"))
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "test_aim_carry.exe")
            script = os.path.join(tmp, "build.bat")
            with open(script, "w") as f:
                src = os.path.join(native, "test_aim_carry.cpp")
                f.write("@echo off\n" + f'call "{bat}" >nul || exit /b 1\n'
                        + f'cl /nologo /O2 /W3 /EHsc "/I{native}" "{src}" "/Fe:{exe}" "/Fo:{tmp}\\\\"\n')
            b = subprocess.run(["cmd", "/c", script], capture_output=True, text=True)
            self.assertEqual(b.returncode, 0, b.stdout + b.stderr)
            r = subprocess.run([exe], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("AIM CARRY OK", r.stdout)


class P:
    def __init__(self, pos, vel=None, alive=True, yaw=0.0, pitch=0.0):
        self.pos, self.vel, self.alive, self.yaw, self.pitch = pos, vel or Vec(), alive, yaw, pitch
        self.vehicle, self.weapon, self.crouching = -1, "dmr", False


class Snap:
    def __init__(self, players):
        self.players = players

    def player(self, i):
        return self.players.get(i)


class BrainTrack(unittest.TestCase):
    def aim(self, tier="noble"):
        return Aim(profiles.make_profile(tier, "camper", random.Random(3)), random.Random(3))

    def test_noble_locked_tracks(self):
        a = self.aim("noble")
        me, him = P(Vec(0, 0, 0)), Vec(10, 0.2, 0)
        out = None
        for k in range(6):                       # swing on, then locked
            out = a.step(k / 30, 1 / 30, me, 4, him, Vec(), False)
            me.yaw, me.pitch = out
        self.assertEqual(a.track_for(*out), 4)

    def test_flick_is_not_tracking(self):
        a = self.aim("average")
        me = P(Vec(0, 0, 0), yaw=1.5)            # 1.5 rad off him: a flick starts
        out = a.step(0.0, 1 / 30, me, 4, Vec(10, 0, 0), Vec(), False)
        self.assertIsNotNone(a.flick)
        self.assertIsNone(a.track_for(*out))

    def test_on_him_any_tier(self):
        for tier in ("novice", "average", "strong", "top", "experimental"):
            a = self.aim(tier)
            me, him = P(Vec(0, 0, 0)), Vec(12, 0, 0)
            me.yaw, me.pitch = angles_to(eye(me), him)
            out = None
            for k in range(30):
                out = a.step(k / 30, 1 / 30, me, 2, him, Vec(), False)
                me.yaw, me.pitch = out
            near = abs(out[0] - a.goal[0]) <= AIM_TRACK_R and abs(out[1] - a.goal[1]) <= AIM_TRACK_R
            self.assertEqual(a.track_for(*out), 2 if a.flick is None and near else None, tier)

    def test_view_changed_after_aim(self):
        a = self.aim("noble")
        me = P(Vec(0, 0, 0))
        out = a.step(0.0, 1 / 30, me, 4, Vec(10, 0, 0), Vec(), False)
        self.assertIsNone(a.track_for(out[0] + 0.3, out[1]))   # something turned the view after the aim: not carried

    def test_looking_about_none(self):
        a = self.aim("noble")
        me = P(Vec(0, 0, 0))
        out = a.step(0.0, 1 / 30, me, None, Vec(10, 0, 0), Vec(), False)
        self.assertIsNone(a.track_for(*out))

    def test_lock_notes(self):
        a = self.aim("demon")
        out = a.lock(P(Vec(0, 0, 0)), 6, Vec(10, 0, 0.6), Vec())
        self.assertEqual(a.track_for(*out), 6)


class Sent(unittest.TestCase):
    def test_track_word(self):
        w = botctl.track_word(300, 3, 5000, 7, 2)            # (2b: shared.h hb_track_*)
        self.assertEqual(w & 31, 4)
        self.assertEqual((w >> 5) & 0x7FF, 5000 & 0x7FF)
        self.assertEqual(((w >> 16) & 15, (w >> 20) & 15, w >> 24), (7, 2, 300 & 0xFF))
        self.assertEqual((botctl.track_word(5, 3) >> 20) & 15, 15)   # (no read tick: no catch-up)
        self.assertEqual((botctl.track_word(5, 3, 10, 99, 99) >> 16) & 0xFF, 14 << 4 | 15)   # (leads capped)
        self.assertEqual(botctl.track_word(5, -1), 0)
        self.assertEqual(botctl.track_word(5, 16), 0)

    def test_aim_ticks(self):
        class B:
            pass
        b, snap = B(), Snap({})
        self.assertEqual(live_bots.aim_ticks(b, snap), {})          # (no read tick)
        snap.read_gt = 9000
        b.aim = Aim(profiles.make_profile("noble", "camper", random.Random(1)), random.Random(1))
        b.aim.noble_lead = 0.1
        self.assertEqual(live_bots.aim_ticks(b, snap), dict(read_tick=9000, lead_t=6, lead_s=2))
        b.aim = Aim(profiles.make_profile("average", "camper", random.Random(1)), random.Random(1))
        self.assertEqual(live_bots.aim_ticks(b, snap)["lead_t"], 3)  # (Aim.step's 0.05 s)

    def test_layout_unchanged(self):
        self.assertEqual(botctl.SIZE, 3622)
        self.assertEqual(botctl.OFF_TRACK + 64, botctl.SIZE)

    def test_aim_track_checks_him(self):
        class B:
            pass
        b, act = B(), live_bots.Action() if hasattr(live_bots, "Action") else None
        if act is None:
            from brain.core import Action
            act = Action()
        b.aim = Aim(profiles.make_profile("noble", "camper", random.Random(1)), random.Random(1))
        b.aim.out = (0.1, 0.0, 3)
        act.yaw, act.pitch = 0.1, 0.0
        self.assertEqual(live_bots.aim_track(b, act, Snap({3: P(Vec(), alive=True)})), 3)
        self.assertEqual(live_bots.aim_track(b, act, Snap({3: P(Vec(), alive=False)})), -1)
        self.assertEqual(live_bots.aim_track(b, act, Snap({})), -1)
        b.aim.out = None
        self.assertEqual(live_bots.aim_track(b, act, Snap({3: P(Vec())})), -1)


if __name__ == "__main__":
    unittest.main()
