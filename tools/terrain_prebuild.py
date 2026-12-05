"""(custom, Nov 21) Build a map's next terrain after a match, in the background (brain/maps.py prebuild_after_match):
the map as it was loaded at that match's start (a pickle written there), against the data the match just saved, filed in
the terrain cache (logs/terrain_cache) so the next match on that map loads it instead of building it while the bots
stand at their spawns. Nothing is built when the cache has it already.

usage: python -I terrain_prebuild.py <next_<map>.pkl>"""
import os
import pickle
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), HERE]

from brain import maps   # noqa: E402


def play_cut(m):
    """(custom, Nov 23) A map variant's window cut to its play area as the next match will load it (brain/maps.py
    load_map, brain/variants.py play_limit): a layout given one since its last match (Renegade) is built at that size,
    under the key the match asks for."""
    from brain.variants import clip, info, play_limit
    if m.get("variant") is None or m.get("window") is None:
        return m
    v = info(m["name"]) or m["variant"]                   # (its variant.json as the match will read it: the play window)
    m["variant"] = v
    whole = tuple(v["window"]) if v.get("window") else tuple(m["window"])
    m["play_window"] = play_limit(m["name"])
    m["window"] = clip(whole, m["play_window"]) if m["play_window"] is not None else whole
    return m


def main(path):
    with open(path, "rb") as f:
        m = pickle.load(f)
    play_cut(m)
    key = maps.cache_key(m)
    if os.path.exists(maps._cache_file(m["name"], key)):
        return f"{m['name']}: cached already" + runner_facts(m, None, key)
    t0 = time.time()
    T = maps._build(m, m.get("window"))
    maps._cache_save(m, key, T, wait=True)
    return f"{m['name']}: built in {time.time() - t0:.1f} s, cached" + runner_facts(m, T, key)


def runner_facts(m, T, key):
    """(custom, Dec 5: fix 4) With the Experimental runner switch on, the layout's runner facts for that terrain
    (brain/experimental_runner.py build_facts), made here once per terrain shape so the match only reads them."""
    from brain import experimental_runner as R
    if not R.switch_on():
        return ""
    if T is None:
        T = maps._cache_load(m, key)
        if T is None:
            return "; runner facts: terrain not read"
    gk = R.geometry_key(T)
    if os.path.exists(R.facts_path(gk)):
        return "; runner facts filed already"
    t0 = time.time()
    R.save_facts(T, key=gk)
    return f"; runner facts made in {time.time() - t0:.1f} s"


if __name__ == "__main__":
    try:
        msg = main(sys.argv[1])
    except Exception as e:
        msg = f"failed: {type(e).__name__}: {e}"
    try:
        with open(os.path.join(maps.CACHE_DIR, "prebuild.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass
