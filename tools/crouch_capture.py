"""Crouch capture: the person's raw input while he crouches, to find the bits Reach's crouch takes (read-only; custom,
Dec 4). Bots never crouched in Reach: native/reach.cpp writes jump, fire and use into a bot's action itself and
maps/_inputs/reach.json has no "crouch" entry, so the brain's crouch press (botctl BTN crouch, HB_BTN_CROUCH) never
reached the game (Experimental's runner pressed it on 75-90% of its rows; the owner: the bot "never once crouched").
Halo 3's was decoded live (maps/_inputs/h3.json "crouch": +0x08 bit 0, +0x38 1.0, +0x80 0x60), Halo 4's is +0x08 bit 0
(native/h4f.cpp); Reach's is decoded here, not guessed.

Each tick: player 0's raw action (botcore copies it to shared memory, hb_shared dbg_action, as tools/boost_capture.py
and tools/reload_capture.py read it) and where he stands, 20 times a second. botcore has to be loaded (the bots on, a
match running).

  python\\python.exe tools\\crouch_capture.py [--minutes 5]     until Ctrl+C, or logs/crouch_capture_<stamp>/stop.txt
  python\\python.exe tools\\crouch_capture.py --summary logs\\crouch_capture_<stamp>

The test: no enemy near, hands off the sticks. Stand still, hold crouch about 2 s, let go, wait about 2 s; eight times
or so. Then crouch-walk a few seconds (hold crouch and walk), and walk a few seconds standing. Summary: every action bit
that came on, how many times it was held like his crouches (HOLD_S), how many shorter or longer runs it had, and the
share of ticks it was on; the crouch's bits are held about eight times for ~2 s and seldom on otherwise. With his place,
his speed walking with the top bit on and off (a crouch-walk is slower). Nothing is written to the game."""
import argparse
import gzip
import json
import math
import os
import struct
import sys
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HZ = 60.0
ACT_N = 0xC0
HOLD_S = (1.0, 4.0)          # s: a run this long is held like one of his ~2 s crouches
WALK_U_S = 0.5               # u/s: faster than this he is walking (the speed check)
# u64 words left out of the ranking: the action's own bookkeeping (+0x00 valid / life, +0x40's high half the weapon
# set +0x44..+0x47, +0xA0.. input history) and the stick / aim floats (+0x10 yaw, +0x14 pitch, +0x1C / +0x20 throttle,
# +0x24 left trigger, +0x38 / +0x3C trigger / vertical), whose bits flicker with every move (the first live capture,
# logs/crouch_capture_20261204-163553, ranked +0x20's float bits over the crouch). (word offset, its bits left out)
SKIP = {0x00: ~0, 0x10: ~0, 0x18: ~0, 0x20: ~0, 0x38: ~0, 0x40: ~0 << 32, 0xA0: ~0, 0xA8: ~0, 0xB0: ~0, 0xB8: ~0}


def capture(out_dir, minutes):
    import botctl
    from brain.live import LiveReach
    os.makedirs(out_dir, exist_ok=True)
    stop = os.path.join(out_dir, "stop.txt")
    m = botctl.shm()
    live, start, n, last, seq0, pos_at, pos = None, time.monotonic(), 0, 0.0, None, 0.0, None
    print(f"capturing reach to {out_dir} (Ctrl+C, {stop} or {minutes} min to stop)", flush=True)
    with gzip.open(os.path.join(out_dir, "samples.jsonl.gz"), "wt", encoding="utf-8", compresslevel=1) as out:
        out.write(json.dumps(dict(meta=dict(game="reach"))) + "\n")
        try:
            while time.monotonic() - start < minutes * 60 and not os.path.exists(stop):
                tick = time.monotonic()
                try:
                    if live is None:
                        live = LiveReach()
                    seq = struct.unpack_from("<I", m, botctl.OFF_DBG_SEQ)[0]
                    if seq == seq0:
                        time.sleep(0.004)
                        continue
                    seq0 = seq
                    act = bytes(m[botctl.OFF_DBG:botctl.OFF_DBG + ACT_N])
                    if tick - pos_at > 0.05:            # (his place 20 times a second)
                        pos_at = tick
                        ps = [p for p in live.players() if p.get("pos") is not None]
                        pos = [round(c, 3) for c in ps[0]["pos"]] if ps else None
                    out.write(json.dumps(dict(t=round(tick - start, 4), act=act.hex(), pos=pos),
                                         separators=(",", ":")) + "\n")
                    n += 1
                    if tick - last > 2.0:
                        last = tick
                        w = struct.unpack_from("<Q", act, 0x08)[0]
                        print(f"{tick - start:6.1f}s  +0x08 {w:#x}  ticks {n}", flush=True)
                    if n % 120 == 0:
                        out.flush()
                except Exception as e:      # the game not up, a map loading, a read racing the game
                    out.write(json.dumps(dict(t=round(time.monotonic() - start, 3), error=f"{type(e).__name__}: {e}")) + "\n")
                    live = None
                    time.sleep(1.0)
                    continue
                time.sleep(max(0.0, 1.0 / HZ - (time.monotonic() - tick)))
        except KeyboardInterrupt:
            pass
    print(f"done: {n} ticks", flush=True)
    summary(out_dir)


def rows(path):
    with gzip.open(os.path.join(path, "samples.jsonl.gz"), "rt", encoding="utf-8") as f:
        try:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    return
                if "act" in d:
                    yield d
        except EOFError:
            return


def bits(act_hex, skip=None):
    """{"+0xOO bit N"} on in this action (u64 words at 8-byte steps), the SKIP bits left out when skip is given."""
    b = bytes.fromhex(act_hex)
    on = set()
    for off in range(0, len(b) - 7, 8):
        w = struct.unpack_from("<Q", b, off)[0] & ~(skip or {}).get(off, 0)
        while w:
            bit = (w & -w).bit_length() - 1
            on.add(f"+0x{off:02X} bit {bit}")
            w &= w - 1
    return on


def runs(ds):
    """{bit: [(rise t, seconds held)]}: every run of each bit, one still on at the end held to the last tick."""
    out, since, was, t = {}, {}, set(), None
    for d in ds:
        t = d["t"]
        on = bits(d["act"], SKIP)
        for b in on - was:
            since[b] = t
        for b in was - on:
            out.setdefault(b, []).append((since[b], t - since.pop(b)))
        was = on
    for b, t0 in since.items():
        out.setdefault(b, []).append((t0, t - t0))
    return out


def speeds(ds, bit):
    """(median speed with bit on, median with it off), u/s, over his place's steps faster than WALK_U_S: walking."""
    on, off, prev = [], [], None
    for d in ds:
        p = d.get("pos")
        if p is None:
            continue
        if prev is not None and p != prev[1] and d["t"] > prev[0]:
            v = math.hypot(p[0] - prev[1][0], p[1] - prev[1][1]) / (d["t"] - prev[0])
            if WALK_U_S < v < 20:
                (on if bit in bits(d["act"]) else off).append(v)
        if prev is None or p != prev[1]:
            prev = (d["t"], p)
    med = lambda v: sorted(v)[len(v) // 2] if v else None
    return med(on), med(off)


def analyse(ds):
    """([(bit, holds like a crouch, shorter runs, longer runs, share of ticks on, median hold s)], ticks): the bits
    held like his crouches first, then those pressed most often (taps count too: the first live capture was mostly
    0.1-0.2 s taps and one 6.6 s hold); SKIP's words and bits on for the whole capture left out."""
    ds = list(ds)
    if not ds:
        return [], 0
    span = max(ds[-1]["t"] - ds[0]["t"], 1e-9)
    out = []
    for b, rs in runs(ds).items():
        if len(rs) == 1 and rs[0][0] <= ds[0]["t"] and rs[0][1] >= span:
            continue                                   # on the whole capture: never pressed
        holds = [s for _, s in rs if HOLD_S[0] <= s <= HOLD_S[1]]
        short = sum(1 for _, s in rs if s < HOLD_S[0])
        long_ = sum(1 for _, s in rs if s > HOLD_S[1])
        share = sum(s for _, s in rs) / span
        h = sorted(holds)
        out.append((b, len(holds), short, long_, share, h[len(h) // 2] if h else None))
    out.sort(key=lambda x: (-x[1], -(x[2] + x[3]), x[4]))
    return out, len(ds)


def summary(path):
    ds = list(rows(path))
    cands, n = analyse(ds)
    print(f"{n} ticks ({(ds[-1]['t'] - ds[0]['t']) if ds else 0:.0f} s); the stick floats and bookkeeping words "
          f"left out (SKIP)")
    if not cands:
        print("no action bit came on: was botcore loaded and a match running?")
        return
    print(f"  bit              holds {HOLD_S[0]:.0f}-{HOLD_S[1]:.0f} s   shorter   longer   on (share)   hold (median s)")
    for b, k, s, lg, share, h in cands[:16]:
        print(f"  {b:16} {k:9} {s:9} {lg:8} {share:10.0%}   {'' if h is None else f'{h:.2f}'}")
    top = cands[0]
    if top[1] or top[2]:
        v_on, v_off = speeds(ds, top[0])
        fmt = lambda v: "-" if v is None else f"{v:.2f}"
        print(f"walking with {top[0]} on: {fmt(v_on)} u/s, off: {fmt(v_off)} u/s (median; a crouch-walk is slower)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=float, default=5.0)
    ap.add_argument("--summary")
    o = ap.parse_args()
    if o.summary:
        summary(o.summary)
        return
    capture(os.path.join(ROOT, "logs", f"crouch_capture_{time.strftime('%Y%m%d-%H%M%S')}"), o.minutes)


if __name__ == "__main__":
    main()
