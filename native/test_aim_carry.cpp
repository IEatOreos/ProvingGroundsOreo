// test_aim_carry.cpp: shared.h hb_carry_tick, the view carried along its man between brain passes (custom, Dec 5).
// Built and run by tools/test_aim_carry.py; prints "AIM CARRY OK" or the first failure, exit code 0 / 1.
#include <stdio.h>
#include <math.h>
#include "shared.h"

static int fails = 0;
static void check(bool ok, const char* what, double got, double want) {
    if (!ok) { printf("FAIL %s: got %.6f want %.6f\n", what, got, want); fails++; }
}
static float yaw_to(const float s[3], const float t[3]) { return atan2f(t[1] - s[1], t[0] - s[0]); }
static float pitch_to(const float s[3], const float t[3]) {
    float h = sqrtf((t[0] - s[0]) * (t[0] - s[0]) + (t[1] - s[1]) * (t[1] - s[1]));
    return atan2f(t[2] - s[2], h);
}

int main() {
    // 1. dead on a man 10 u off crossing at 2.5 u/s: every tick the view is on where he is now
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {10, 0, 0}, y, p;
        hb_carry_tick(&c, 1, 1, 100, 7, s, 9, t, yaw_to(s, t), pitch_to(s, t), &y, &p);
        check(fabsf(y) < 1e-6f, "first tick is the action", y, 0);
        for (int k = 1; k <= 12; k++) {
            t[1] = 2.5f * k / 60.0f;
            hb_carry_tick(&c, 1, 1, 100 + k, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
        }
        check(fabsf(y - yaw_to(s, t)) < 1e-4f, "crossing man tracked", y, yaw_to(s, t));
        check(fabsf(p) < 1e-5f, "pitch kept level", p, 0);
    }
    // 2. its error stays: a view 0.02 rad off him keeps about 0.02 rad off as he moves (the tier's aim error / lead)
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {10, 0, 0}, y, p;
        hb_carry_tick(&c, 1, 1, 0, 7, s, 9, t, 0.02f, 0.0f, &y, &p);
        for (int k = 1; k <= 10; k++) { t[1] = 2.0f * k / 60.0f; hb_carry_tick(&c, 1, 1, k, 7, s, 9, t, 0.02f, 0.0f, &y, &p); }
        float off = y - yaw_to(s, t);
        check(fabsf(off - 0.02f) < 0.002f, "error offset kept", off, 0.02f);
    }
    // 3. our own strafe: he stands, we move 0.5 u sideways, the view turns to keep on him
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {8, 0, 1}, y, p;
        float y0 = yaw_to(s, t), p0 = pitch_to(s, t);
        hb_carry_tick(&c, 1, 1, 0, 7, s, 9, t, y0, p0, &y, &p);
        for (int k = 1; k <= 12; k++) { s[1] = 0.5f * k / 12.0f; hb_carry_tick(&c, 1, 1, k, 7, s, 9, t, y0, p0, &y, &p); }
        check(fabsf(y - yaw_to(s, t)) < 1e-4f, "own strafe yaw", y, yaw_to(s, t));
        check(fabsf(p - pitch_to(s, t)) < 1e-4f, "own strafe pitch", p, pitch_to(s, t));
    }
    // 4. a stall: carried for HB_CARRY_TICKS, then held where it stopped
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {10, 0, 0}, y, p, at_end = 0;
        hb_carry_tick(&c, 1, 1, 0, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
        for (int k = 1; k <= 40; k++) {
            t[1] = 2.5f * k / 60.0f;
            hb_carry_tick(&c, 1, 1, k, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
            if (k == HB_CARRY_TICKS) at_end = y;
        }
        check(c.on == 2, "held after a stall", c.on, 2);
        check(fabsf(y - at_end) < 1e-7f, "held where it stopped", y, at_end);
    }
    // 5. not tracking (ok 0): the action as sent, every tick
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {10, 0, 0}, y, p;
        hb_carry_tick(&c, 1, 0, 0, 7, s, 9, t, 0.3f, -0.1f, &y, &p);
        t[1] = 1.0f;
        hb_carry_tick(&c, 1, 0, 1, 7, s, 9, t, 0.3f, -0.1f, &y, &p);
        check(y == 0.3f && p == -0.1f, "untracked view untouched", y, 0.3f);
    }
    // 6. a new action starts from its own view; a new life of his (another unit) stops the carry
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {10, 0, 0}, y, p;
        hb_carry_tick(&c, 1, 1, 0, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
        t[1] = 0.5f; hb_carry_tick(&c, 1, 1, 1, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
        hb_carry_tick(&c, 2, 1, 2, 7, s, 9, t, 0.4f, 0.0f, &y, &p);
        check(y == 0.4f, "new action resets", y, 0.4f);
        float held = y;
        t[1] = 0.6f; hb_carry_tick(&c, 2, 1, 3, 7, s, 10, t, 0.4f, 0.0f, &y, &p);
        check(c.on == 2 && y == held, "his new life stops it", y, held);
    }
    // 7. a teleport (respawn read, 3 u in a tick): held, not swung after it
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {10, 0, 0}, y, p;
        hb_carry_tick(&c, 1, 1, 0, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
        t[1] = 3.0f; hb_carry_tick(&c, 1, 1, 1, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
        check(c.on == 2 && y == 0.0f, "teleport held", y, 0);
    }
    // 8. the hand's limit: a man crossing 1 u away at 5 u/s turns the view at most HB_CARRY_TURN a tick
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {1, 0, 0}, y, p, last = 0;
        hb_carry_tick(&c, 1, 1, 0, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
        bool ok = true;
        for (int k = 1; k <= 12; k++) {
            t[1] = 5.0f * k / 60.0f;
            hb_carry_tick(&c, 1, 1, k, 7, s, 9, t, 0.0f, 0.0f, &y, &p);
            if (fabsf(y - last) > HB_CARRY_TURN + 1e-6f) ok = false;
            last = y;
        }
        check(ok, "turn limit", last, HB_CARRY_TURN);
    }
    // 9. across the back (yaw near pi, sent unwrapped as 3.1): no spin the long way round
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t[3] = {-10, 0.4f, 0}, y, p;
        float y0 = 3.1f;
        hb_carry_tick(&c, 1, 1, 0, 7, s, 9, t, y0, 0.0f, &y, &p);
        t[1] = -0.4f;
        for (int k = 1; k <= 6; k++) hb_carry_tick(&c, 1, 1, k, 7, s, 9, t, y0, 0.0f, &y, &p);
        check(fabsf(y - y0) < 0.2f, "wrap near pi", y, y0);
    }
    // 10. (2b) caught up at once from the aim's own tick: he stood still while the bot strafed 1 u during a slow think;
    // the view sent was dead on him from where the bot was then: on arrival it is dead on him from where it is now
    {
        hb_carry c = {};
        float s_then[3] = {0, 0, 0}, s[3] = {0, 1.0f, 0}, t[3] = {6, 0, 0}, y, p;
        float y0 = yaw_to(s_then, t);
        hb_carry_tick(&c, 1, 1, 50, 7, s, 9, t, y0, 0.0f, &y, &p, s_then, t);
        check(fabsf(y - yaw_to(s, t)) < 1e-4f, "caught up on arrival", y, yaw_to(s, t));
        hb_carry_tick(&c, 1, 1, 51, 7, s, 9, t, y0, 0.0f, &y, &p, s_then, t);   // (and stays on him after)
        check(fabsf(y - yaw_to(s, t)) < 1e-4f, "kept after catch-up", y, yaw_to(s, t));
    }
    // 11. (2b) he moved while it thought: on arrival the view is on where he is now
    {
        hb_carry c = {};
        float s[3] = {0, 0, 0}, t_then[3] = {10, 0, 0}, t[3] = {10, 0.8f, 0}, y, p;
        hb_carry_tick(&c, 1, 1, 50, 7, s, 9, t, 0.0f, 0.0f, &y, &p, s, t_then);
        check(fabsf(y - yaw_to(s, t)) < 1e-4f, "his move caught up", y, yaw_to(s, t));
    }
    // 12. (2b) a catch-up past HB_CATCHUP_MAX is not made (a wrong place read): the view as sent, carried from now
    {
        hb_carry c = {};
        float s_then[3] = {0, -5, 0}, s[3] = {0, 0, 0}, t[3] = {3, 0, 0}, y, p;
        hb_carry_tick(&c, 1, 1, 50, 7, s, 9, t, 0.0f, 0.0f, &y, &p, s_then, t);
        check(y == 0.0f && c.on == 1, "too far: not caught up", y, 0);
    }
    // 13. the word (tools/botctl.py track_word): fields, the read tick's wrap
    {
        uint32_t w = (300u & 0xFF) << 24 | 2u << 20 | 7u << 16 | (5000u & 0x7FF) << 5 | (0 + 1);
        check(hb_track_target(w) == 0 && hb_track_seq_ok(w, 300) && !hb_track_seq_ok(w, 301), "word target / seq", 0, 0);
        check(hb_track_lead_t(w) == 7 && hb_track_lead_s(w) == 2, "word leads", hb_track_lead_t(w), 7);
        check(hb_track_tick(5012, hb_track_read(w)) == 5000, "read tick", hb_track_tick(5012, hb_track_read(w)), 5000);
        check(hb_track_tick(5000 + 2047, hb_track_read(w)) == 5000, "read tick, 2047 later", 0, 0);
    }
    if (fails) return 1;
    printf("AIM CARRY OK\n");
    return 0;
}
