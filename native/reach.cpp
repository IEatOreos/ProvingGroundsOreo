// reach.cpp: Halo: Reach (haloreach.dll, MCC 1.3528) player bots, the Halo 3 plan (h3.cpp) with
// Reach's offsets (docs/REACH-01). Differences from H3: array header element size +0x20, max
// +0x2C, data pointer +0x50; TLS block +0x10 objects, +0x18 players, +0x48 game globals (+0x2D8:
// 16 player configurations of 0xA0 bytes); players update FUN_180047050 (actions +0x10 +
// index * 0xA8); player_new_at_index FUN_180043dc8; config +8 controller (byte), +0xC user,
// +0x10 machine identifier, +0x16 player identifier, +0x20 configuration (name first), +0x98 team
// (byte); player (0x490) +0x28 unit, +0xB0 name.
// Original H3 notes follow.
// - Engine globals live in thread-local storage: game thread's TLS block for halo3.dll
//   (ThreadLocalStoragePointer[_tls_index]) +0x10 players array header, +0x38 object header
//   array, +0x48 game globals (+0x200: 16 player configurations of 0xB8 bytes, the match's
//   players). Array header: +0x20 max, +0x24 element size, +0x48 data pointer.
// - players update FUN_1800e444c(actions): actions +8 = bitmask of players with an action,
//   +0x10 + index * 0x88 = each player's action (FUN_1800e8dd8 turns it into unit control).
//   We hook it (game thread, every tick): run the brain's commands, copy player 0's action for
//   the debug view, write each driven bot's action, call the original.
// - player_new_at_index FUN_1800e20dc(index, config, 0): config +0 valid, +1 no machine, +2
//   controller, +4 user, +8 machine (6 bytes), +0x10 player identifier, +0x18 configuration
//   (0xA0 bytes, copied to player +0x58 and +0xF8: name at +0x18 and +0x90, team int at +0xB0).
#include <windows.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
#include <intrin.h>
#include "shared.h"
#include "film.h"
#include "armory.h"                                   // (custom, Nov 19: the Armory's pieces worn in matches)
#include "third_party/minhook/include/MinHook.h"

extern hb_shared* g_shm;
void logf(const char* fmt, ...);
void report_note_bot(int index, const wchar_t* name, const wchar_t* tag, int team, const wchar_t* clan,
                     const uint16_t* emblem);   // report.cpp
void bot_service_tag(const wchar_t* name, wchar_t tag[4]);                                                // report.cpp

static uint8_t* g_hr;
static uint8_t g_hr_patch[5];
static DWORD g_hr_tls_index;
static const uintptr_t HR_PLAYERS_UPDATE = 0x47050, HR_PLAYER_NEW_AT = 0x43DC8;
static const size_t HR_PLAYER_SIZE = 0x490, HR_ACTION = 0xA8, HR_CONFIG = 0xA0;
typedef void(__fastcall* hr_update_fn)(uint8_t* actions);
typedef int(__fastcall* hr_new_at_fn)(int index, uint8_t* config, char flag);
static hr_update_fn o_hr_update;

static uint8_t* hr_tls() {                    // game thread only
    void** arr = (void**)__readgsqword(0x58);
    return arr ? (uint8_t*)arr[g_hr_tls_index] : nullptr;
}

static uint8_t* hr_player(uint8_t* tls, int index) {
    uint8_t* hdr = *(uint8_t**)(tls + 0x18);
    if (!hdr || index < 0 || index >= *(int32_t*)(hdr + 0x2C)) return nullptr;
    uint8_t* data = *(uint8_t**)(hdr + 0x50);
    return data ? data + (size_t)index * HR_PLAYER_SIZE : nullptr;
}
static bool hr_live(uint8_t* tls, int index) { uint8_t* p = hr_player(tls, index); return p && *(uint16_t*)p != 0; }

// objects: [tls+0x10] header, data +0x50: 0x18-byte entries (+0 salt, +4 type, +0x10 object
// address). Object +0x14 parent, +0x44 position; unit +0x34A weapon in hand (index), +0x34C weapon set
// and wanted primary / secondary index (the action's +0x44..+0x47), +0x350 4 weapon handles.
static uint8_t* hr_object(uint8_t* tls, uint32_t handle) {
    uint8_t* hdr = *(uint8_t**)(tls + 0x10);
    if (!hdr || handle == 0xFFFFFFFFu || (int)(handle & 0xFFFF) >= *(int32_t*)(hdr + 0x2C)) return nullptr;
    uint8_t* e = *(uint8_t**)(hdr + 0x50) + (size_t)(handle & 0xFFFF) * 0x18;
    return *(uint16_t*)e == handle >> 16 ? *(uint8_t**)(e + 0x10) : nullptr;
}

// --- Third person (upstream 0.3.0, build 20261116-2330; the BOTS panel's Experimental tab, third_person.cpp the view):
// Reach's own following camera on the local player on foot. (custom, Nov 24, owner: "Reach only, off by default") the
// three camera hooks are made only once the switch is first turned on (hr_tp_hook, botcore's loop), each after its
// first bytes read as the decoded build's; with the switch off they pass straight through, and with it never on this
// haloreach.dll is not touched for it at all.
// His notes: decoded live Nov 16 (logs/tmp/director_dump.py, ghidra RefsTo): "director globals" [TLS + 0x188]
// (FUN_1800C3EB4), directors 0x1AC apart (FUN_1800C4DCC), each +8 its camera object; FUN_1800C5834 (director, mode, 0,
// 0) sets the mode: 0 following (vtable rva 0xA2DF68, target +8), 3 first person (0x9D8440); the mode now at
// [TLS+0x188] + 0x6B8 + i * 0xC. The following update FUN_1801DCADC builds the view as Halo 3's (out +4, +0x10, +0x2C).
// The local player's unit: FUN_1800C57D8(0). The director keeps its wanted camera at +0x190 and puts it back each tick
// (FUN_1801DAF84: 3 and on foot = first person), so third person sets it too. A scope up (unit +0x383, -1 none: the
// first person camera's zoom, FUN_1800C6EE8) is first person until it comes down
bool tp_on();
void tp_keys();
void tp_up(const float f[3], float up[3]);
void tp_view(const float eye[3], const float at[3], float f[3], float off[3], float* dist, float units,
             float (*clear)(const float from[3], const float by[3]));
static const uintptr_t HR_CAM_SET = 0xc5834, HR_CAM_FOLLOW_UPDATE = 0x1dcadc, HR_LOCAL_UNIT = 0xc57d8,
                       HR_DIRECTORS = 0x188, HR_MODE_AT = 0x6B8, HR_WANT = 0x190, HR_UNIT_ZOOM = 0x383;
static const uintptr_t HR_CAM_FOLLOW_VTABLE = 0xa2df68;   // the following camera's vtable (slot 2 its update)
static const uint8_t HR_CAM_FOLLOW_PROLOGUE[16] = {0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x18, 0x55, 0x56, 0x57, 0x41, 0x54, 0x41, 0x55, 0x41, 0x56};
static const uint8_t HR_CAM_SET_PROLOGUE[16] = {0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x48, 0x89, 0x68, 0x10, 0x48, 0x89, 0x70, 0x18, 0x48};
static const uintptr_t HR_CAM_FIRST_UPDATE = 0xc6ee8;   // the first person camera's update (vtable 0x9D8440 slot 2)
static const uint8_t HR_CAM_FIRST_PROLOGUE[16] = {0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x10, 0x48, 0x89, 0x68, 0x18, 0x56, 0x57, 0x41, 0x55, 0x41};
typedef void(__fastcall* hr_follow_fn)(uint8_t* cam, int player, float x, uint32_t* out);
static hr_follow_fn g_hr_follow_orig, g_hr_first_orig;
static bool gr_tp_on;
static volatile bool gr_tp_ok;                    // (custom) the follow and mode hooks are on (set last, by hr_tp_hook)
static uint8_t* volatile gr_tp_cam;               // local player 0's camera object (director 0 + 8)
static uint8_t* volatile gr_tp_body;              // ... its body (on foot, alive)
static uint8_t* volatile gr_tp_scoped;            // ... its body while a scope has it in first person
static volatile uint32_t gr_tp_unit = 0xFFFFFFFFu;
// the third argument is the transition's time, a float in xmm2 (h3.cpp h3_set_fn; here +0xC5834 stores it at director
// +0x17C, +0xC5D1A)
typedef char(__fastcall* hr_set_fn)(uint8_t* director, int mode, float time, char force);
static hr_set_fn g_hr_set_orig;
static uint8_t* volatile gr_tp_hold;              // director 0 while third person holds, else null
static volatile uint64_t gr_tp_tick;              // when hr_tp_apply last ran with third person on: a stale hold (the
                                                  // last match's, its director rebuilt for a new map) is never used

// The scope the player's own input asks for this tick (the unit drops its zoom on a hit while the input still asks, and
// the game puts it back; the camera went to the shoulder and back, live Nov 17, twice in 40 s): out of the scope only
// with the unit's zoom down and the action's zoom level (+HR_ACT_ZOOM) no longer asking, or the zoom down for
// HR_ZOOM_BLIP_MS. With HR_ACT_ZOOM 0 the action is not read and the unit's byte alone decides
static const int HR_ACT_ZOOM = 0x4A;
static const uint64_t HR_ZOOM_BLIP_MS = 150;
static volatile bool gr_tp_asks;
static volatile uint64_t gr_tp_down_since;

static bool hr_scope_gone(const uint8_t* body) {
    if ((int8_t)body[HR_UNIT_ZOOM] != -1) { gr_tp_down_since = 0; return false; }
    uint64_t now = GetTickCount64();
    if (!gr_tp_down_since) gr_tp_down_since = now;
    return !gr_tp_asks || now - gr_tp_down_since > HR_ZOOM_BLIP_MS;
}

// out of the scope on the frame it drops: the switch back (hr_tp_apply) waits for the next tick, which showed a frame
// of plain first person (one frame, zooming out); so the first person camera's own update puts the following camera in
// and has it make this frame's view
static void __fastcall hr_first_hook(uint8_t* cam, int player, float x, uint32_t* out) {
    __try {
        uint8_t* body = GetTickCount64() - gr_tp_tick < 250 ? gr_tp_scoped : nullptr;   // (this match's, this second)
        if (gr_tp_on && body && cam == gr_tp_cam && hr_scope_gone(body) && g_hr_set_orig) {
            uint8_t* dg = cam - 8;
            gr_tp_scoped = nullptr;
            gr_tp_body = body;
            *(int32_t*)(dg + HR_WANT) = 0;
            gr_tp_hold = dg;
            g_hr_set_orig(dg, 0, 0, 0);
            if (*(uint8_t**)cam == g_hr + HR_CAM_FOLLOW_VTABLE) {   // (now the following camera: its update, slot 2)
                ((hr_follow_fn)(*(void***)cam)[2])(cam, player, x, out);
                return;
            }
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    g_hr_first_orig(cam, player, x, out);
}

// the game's line test, as its camera keeps itself out of walls (Reach's camera probe FUN_1800CA2C4 calls
// FUN_18012AFCC(flags, 0, from, to, ignore, ignore, ignore, result), result +4 the share of the way; its flags
// FUN_1800CB3A0: the global at +0x28B83A8 with 0x100000 low and 0x2985 high). third_person.cpp's crosshair meets the aim
// where this line stops (bullets on the crosshair at any range). Called only when its first bytes and its body at +0x13
// read as the decoded build's (gr_line_ok)
static const uintptr_t HR_LINE = 0x12afcc, HR_LINE_FLAGS = 0x28b83a8;
static const uint8_t HR_LINE_HEAD[4] = {0x48, 0x83, 0xEC, 0x68};
static const uint8_t HR_LINE_BODY[12] = {0xF3, 0x41, 0x0F, 0x10, 0x01, 0xF3, 0x41, 0x0F, 0x5C, 0x00, 0x48, 0x8B};   // at +0x13
typedef char(__fastcall* hr_line_fn)(uint64_t flags, uint64_t zero, const float* from, const float* to, uint32_t a,
                                     uint32_t b, uint32_t c, void* result);
static volatile bool gr_line_ok;

static float hr_tp_clear(const float from[3], const float by[3]) {
    if (!gr_line_ok) return 1;
    __try {
        uint64_t g = *(uint64_t*)(g_hr + HR_LINE_FLAGS);
        uint64_t flags = ((g | 0x100000ull) & 0xFFFFFFFFull) | ((uint64_t)((uint32_t)(g >> 32) | 0x2985u) << 32);
        float a[3] = {from[0], from[1], from[2]};       // (copies: the game's own camera point is never handed over)
        float to[3] = {from[0] + by[0], from[1] + by[1], from[2] + by[2]};
        alignas(16) uint8_t res[0x400] = {};
        if (!((hr_line_fn)(g_hr + HR_LINE))(flags, 0, a, to, gr_tp_unit, 0xFFFFFFFFu, 0xFFFFFFFFu, res)) return 1;
        float t = *(float*)(res + 4);
        return t < 0 ? 0 : t > 1 ? 1 : t;
    } __except (EXCEPTION_EXECUTE_HANDLER) { gr_line_ok = false; return 1; }
}

// where the gun's shots start: the first person camera's own eye (FUN_1800C73D4 calls FUN_18048A1C0(unit, out)); called
// only when its first bytes read as the decoded build's (gr_eye_ok)
static const uintptr_t HR_UNIT_EYE = 0x48a1c0;
static const uint8_t HR_UNIT_EYE_HEAD[16] = {0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x48, 0x89, 0x70, 0x10, 0x48, 0x89, 0x78, 0x18, 0x55};
static volatile bool gr_eye_ok;

static void __fastcall hr_follow_hook(uint8_t* cam, int player, float x, uint32_t* out) {
    g_hr_follow_orig(cam, player, x, out);
    __try {
        uint8_t* body = gr_tp_body;
        if (!gr_tp_on || cam != gr_tp_cam || !body || !(out[0] & 1) || *(uint32_t*)(cam + 8) != gr_tp_unit) return;
        // the game's own pivot (out +4: the body's head, as drawn each frame) is the eye: the body's tick position (+0x44)
        // steps 30 times a second under a body drawn smoothly between, and the view shook (Nov 16)
        float eye[3] = {((float*)out)[1], ((float*)out)[2], ((float*)out)[3]};
        if (gr_eye_ok) {
            __try { ((void(__fastcall*)(uint32_t, float*))(g_hr + HR_UNIT_EYE))(gr_tp_unit, eye); }
            __except (EXCEPTION_EXECUTE_HANDLER) { gr_eye_ok = false; }
        }
        tp_view(eye, (const float*)(out + 1), (float*)(out + 0xB), (float*)(out + 4), (float*)(out + 9), 1.0f, hr_tp_clear);
        tp_up((const float*)(out + 0xB), (float*)(out + 0xE));   // (third_person.cpp tp_up)
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
}

// the mode setter: while third person holds (on foot, alive, no scope), the game's own first person calls for the
// local director (respawn, the director's per-tick pick and the rest of its ~40 callers) give the following camera
static int gr_tp_logged;

static char __fastcall hr_set_hook(uint8_t* director, int mode, float time, char force) {
    if (mode == 3 && director && director == gr_tp_hold && GetTickCount64() - gr_tp_tick < 250 &&
        *(uint8_t**)(director + 8) == g_hr + HR_CAM_FOLLOW_VTABLE) {
        if (gr_tp_logged < 8) {
            gr_tp_logged++;
            logf("reach third person: first person asked by +0x%llx: following kept",
                 (unsigned long long)((uint8_t*)_ReturnAddress() - g_hr));
        }
        mode = 0;
        time = 0;                                 // into our view at once
    }
    return g_hr_set_orig(director, mode, time, force);
}

static void hr_reticle(uint8_t* tls, uint8_t* o);   // (#65: the reticle smaller on foot with no scope up; o null: put back)
static void hr_reticle_forget();
bool bots_panel_tp_reticle();                       // (bots_panel.cpp: the Smaller reticle switch under Third person)

static void hr_tp_apply(uint8_t* tls, const uint8_t* actions) {   // the game thread, each tick (not in a film)
    if (HR_ACT_ZOOM && (*(const uint32_t*)(actions + 8) & 1)) gr_tp_asks = (int8_t)actions[0x10 + HR_ACT_ZOOM] != -1;   // (player 0's action)
    uint8_t* dg = *(uint8_t**)(tls + HR_DIRECTORS);
    gr_tp_hold = nullptr;
    if (!dg || !gr_tp_ok) return;
    int mode = *(int32_t*)(dg + HR_MODE_AT);
    hr_set_fn set = g_hr_set_orig;
    if (!tp_on()) {
        if (gr_tp_on) { *(int32_t*)(dg + HR_WANT) = 3; if (mode == 0) set(dg, 3, 0, 0); }   // off: first person (a third person seat puts its own back)
        gr_tp_on = false;
        gr_tp_body = gr_tp_scoped = nullptr;
        hr_reticle(tls, nullptr);
        return;
    }
    gr_tp_on = true;
    gr_tp_tick = GetTickCount64();
    tp_keys();
    uint32_t unit = ((uint32_t(__fastcall*)(int))(g_hr + HR_LOCAL_UNIT))(0);
    uint8_t* o = hr_object(tls, unit);
    gr_tp_unit = unit;
    gr_tp_cam = dg + 8;
    if (!o || *(uint32_t*)(o + 0x14) != 0xFFFFFFFFu) { gr_tp_body = gr_tp_scoped = nullptr; hr_reticle(tls, nullptr); return; }   // dead, or in a seat
    gr_tp_body = o;
    // a scope up: first person (out again: hr_first_hook, that frame); kept through a drop the input did not ask for
    if ((int8_t)o[HR_UNIT_ZOOM] != -1 || (gr_tp_scoped == o && mode == 3 && !hr_scope_gone(o))) {
        *(int32_t*)(dg + HR_WANT) = 3;
        if (mode == 0) set(dg, 3, 0, 0);
        gr_tp_scoped = o;
        hr_reticle(tls, nullptr);
        return;
    }
    gr_tp_scoped = nullptr;
    hr_reticle(tls, bots_panel_tp_reticle() ? o : nullptr);
    *(int32_t*)(dg + HR_WANT) = 0;           // the camera the director puts back each tick: following
    gr_tp_hold = dg;
    if (mode == 3) {
        set(dg, 0, 0, 0);
        static int sets;
        if (sets++ < 4) logf("reach third person: following set, mode now %d", *(int32_t*)(dg + HR_MODE_AT));
    }
}

// (custom, Nov 24) a Theater film: nothing of ours on its cameras (its follow and first person views stay the game's)
static void hr_tp_film() {
    gr_tp_hold = nullptr;
    gr_tp_body = gr_tp_scoped = nullptr;
    if (g_hr) hr_reticle(nullptr, nullptr);       // (#65: the full reticle back)
}

// (custom, Nov 24) the camera hooks, made from botcore's loop (reach_watch) the first time the switch is seen on for
// this haloreach.dll: each target's first 16 bytes must read as the decoded build's (the follow update and the mode
// setter both, else no third person; the first person update on its own, else out of a scope a tick late). Tried once a
// load: another build of the game is left alone and logged once. Kept on (passing through) when the switch goes off
static uint8_t* g_hr_tp_mod;                    // the haloreach.dll the camera hooks are on, or null
static uint8_t* g_hr_tp_tried;                  // the one they were last tried on
static bool g_hr_tp_first;                      // the first person update's hook is on too

// (custom, Nov 27) a hook made again after haloreach.dll reloaded. MinHook keeps every hook it could not remove: a
// remove of a hook whose dll has unloaded fails (its memory is gone) and the entry stays. botcore_pg64.log, Nov 27:
// the dll moved from ...569E0000 to ...748C0000 and back after a match; at the old address again every create was
// refused as already made: the players update a tick late ("h3 hook failed"), the member guard and netcheck never,
// and in the film that followed a stand-in's bot came back on its stand-in machine (unlike in the match). Now that
// the address is mapped again, the stale entry is removed (it writes back the same dll's own bytes; no thread can be
// in it, its jump is not in the fresh code) and the hook made again.
static MH_STATUS hr_mh_create(uint8_t* at, void* detour, void** orig) {
    MH_STATUS s = MH_CreateHook(at, detour, orig);
    if (s != MH_ERROR_ALREADY_CREATED) return s;
    MH_STATUS r = MH_ERROR_UNSUPPORTED_FUNCTION;
    __try { r = MH_RemoveHook(at); } __except (EXCEPTION_EXECUTE_HANDLER) {}
    s = r == MH_OK ? MH_CreateHook(at, detour, orig) : s;
    logf("reach: a hook left from an earlier load at %p %s", at, s == MH_OK ? "removed and made again" : "could not be made again");
    return s;
}

static void hr_tp_unhook() {                    // (the dll reloaded: its old hooks out, our state with them)
    gr_tp_ok = false;
    gr_tp_on = false;
    gr_tp_hold = nullptr;
    gr_tp_body = gr_tp_scoped = nullptr;
    hr_reticle_forget();                        // (#65: the old load's tags are gone: nothing written back)
    gr_tp_cam = nullptr;
    gr_line_ok = gr_eye_ok = false;
    if (g_hr_tp_mod) {
        __try {
            MH_RemoveHook(g_hr_tp_mod + HR_CAM_FOLLOW_UPDATE);
            MH_RemoveHook(g_hr_tp_mod + HR_CAM_SET);
            if (g_hr_tp_first) MH_RemoveHook(g_hr_tp_mod + HR_CAM_FIRST_UPDATE);
        } __except (EXCEPTION_EXECUTE_HANDLER) {}
    }
    g_hr_tp_mod = g_hr_tp_tried = nullptr;
    g_hr_tp_first = false;
}

static void hr_tp_hook(uint8_t* mod) {
    if (!mod || g_hr_tp_mod == mod || g_hr_tp_tried == mod || !tp_on()) return;
    g_hr_tp_tried = mod;
    __try {
        gr_line_ok = !memcmp(mod + HR_LINE, HR_LINE_HEAD, sizeof HR_LINE_HEAD) &&
                     !memcmp(mod + HR_LINE + 0x13, HR_LINE_BODY, sizeof HR_LINE_BODY);   // (the aim's wall test)
        gr_eye_ok = !memcmp(mod + HR_UNIT_EYE, HR_UNIT_EYE_HEAD, sizeof HR_UNIT_EYE_HEAD);
        if (memcmp(mod + HR_CAM_SET, HR_CAM_SET_PROLOGUE, sizeof HR_CAM_SET_PROLOGUE) ||
            memcmp(mod + HR_CAM_FOLLOW_UPDATE, HR_CAM_FOLLOW_PROLOGUE, sizeof HR_CAM_FOLLOW_PROLOGUE)) {
            logf("reach third person: the cameras are not the decoded build: no third person");
            return;
        }
        if (hr_mh_create(mod + HR_CAM_FOLLOW_UPDATE, (void*)&hr_follow_hook, (void**)&g_hr_follow_orig) != MH_OK) {
            logf("reach third person: the follow camera hook was not made: no third person");
            return;
        }
        if (hr_mh_create(mod + HR_CAM_SET, (void*)&hr_set_hook, (void**)&g_hr_set_orig) != MH_OK) {
            MH_RemoveHook(mod + HR_CAM_FOLLOW_UPDATE);
            logf("reach third person: the camera mode hook was not made: no third person");
            return;
        }
        bool first = !memcmp(mod + HR_CAM_FIRST_UPDATE, HR_CAM_FIRST_PROLOGUE, sizeof HR_CAM_FIRST_PROLOGUE) &&
                     hr_mh_create(mod + HR_CAM_FIRST_UPDATE, (void*)&hr_first_hook, (void**)&g_hr_first_orig) == MH_OK;
        if (MH_EnableHook(mod + HR_CAM_FOLLOW_UPDATE) != MH_OK || MH_EnableHook(mod + HR_CAM_SET) != MH_OK) {
            MH_RemoveHook(mod + HR_CAM_FOLLOW_UPDATE);
            MH_RemoveHook(mod + HR_CAM_SET);
            if (first) MH_RemoveHook(mod + HR_CAM_FIRST_UPDATE);
            logf("reach third person: the camera hooks did not go on: no third person");
            return;
        }
        if (first && MH_EnableHook(mod + HR_CAM_FIRST_UPDATE) != MH_OK) { MH_RemoveHook(mod + HR_CAM_FIRST_UPDATE); first = false; }
        if (!first) logf("reach third person: first person camera not the decoded build: out of a scope a tick late");
        g_hr_tp_first = first;
        g_hr_tp_mod = mod;
        gr_tp_ok = true;
        logf("reach third person: camera hooks on (wall test %s, eye %s)", gr_line_ok ? "on" : "off",
             gr_eye_ok ? "on" : "off");
    } __except (EXCEPTION_EXECUTE_HANDLER) { gr_tp_ok = false; }
}

// First person passenger (upstream 0.3.0, build 20261115-0215; passenger_fp.cpp): every vehicle's seat block, its tag's
// data +0x444 (count) / +0x448 (packed address), 0x12C a seat (his live Boneyard Nov 15, read-only probe: Warthog
// 04020014 00000870 08001c10 08001c10, Mongoose 00020014 00000170 ..., Scorpion, Ghost, Banshee the same layout). The
// tag's data: the instance table at haloreach+0xC1A600 (+4 + index * 8: a packed address), unpacked as brain/live.py
// LiveReach._unpack (bases at +0x4E39F20 by the top 4 bits, plus 4 x the value). (custom, Nov 24, owner: "off by
// default") off, or in a Theater film, nothing is patched and what was patched is put back
bool fp_on();
bool fp_tag_seats(uint8_t* data, int off, int stride, uint32_t keep, uint8_t* (*unpack)(uint32_t), const char* game,
                  uint32_t key);
void fp_restore(const char* tag);
void fp_forget();
void fp_check(uint8_t* (*seat_at)(uint32_t key, int seat), const char* tag);
static const uintptr_t HR_TAG_TABLE = 0xC1A600, HR_TAG_BASES = 0x4E39F20;
static const int HR_SEATS_AT = 0x444, HR_SEAT_STRIDE = 0x12C;
static uint8_t* hr_unpack(uint32_t v) { return *(uint8_t**)(g_hr + HR_TAG_BASES + 8 * (v >> 28)) + (uint64_t)v * 4; }
static uint8_t* hr_seat_at(uint32_t tag_index, int seat) {   // (custom, Nov 24: passenger_fp.cpp fp_check) a seat by its tag
    uint8_t* table = *(uint8_t**)(g_hr + HR_TAG_TABLE);
    if (!table || tag_index > 0xFFFF || seat < 0) return nullptr;
    uint8_t* d = hr_unpack(*(uint32_t*)(table + 4 + (size_t)tag_index * 8));
    int n = *(int32_t*)(d + HR_SEATS_AT);
    if (n < 1 || n > 16 || seat >= n) return nullptr;
    return hr_unpack(*(uint32_t*)(d + HR_SEATS_AT + 4)) + (size_t)seat * HR_SEAT_STRIDE;
}
static void hr_passenger_fp(uint8_t* tls, uint32_t tick, bool film) {
    static uint32_t last_tick = 0, next_at = 0;
    if (tick < last_tick) { fp_check(hr_seat_at, "reach"); next_at = 0; }   // a new match: (custom) only seats still its map's
    last_tick = tick;
    if (!fp_on() || film) { fp_restore("reach"); return; }
    if (tick < next_at) return;
    next_at = tick + 30;                                      // (every half second: a vehicle that spawns later)
    uint8_t* hdr = *(uint8_t**)(tls + 0x10);
    uint8_t* ents = hdr ? *(uint8_t**)(hdr + 0x50) : nullptr;
    uint8_t* table = *(uint8_t**)(g_hr + HR_TAG_TABLE);
    if (!ents || !table) return;
    for (int i = 0, mx = *(int32_t*)(hdr + 0x2C); i < mx; i++) {
        uint8_t* e = ents + (size_t)i * 0x18;
        uint8_t* o = *(uint8_t**)(e + 0x10);
        if (!*(uint16_t*)e || e[4] != 1 || !o) continue;      // vehicles
        uint32_t tag = *(uint32_t*)o;
        uint8_t* d = hr_unpack(*(uint32_t*)(table + 4 + (size_t)(tag & 0xFFFF) * 8));
        fp_tag_seats(d, HR_SEATS_AT, HR_SEAT_STRIDE, 0x0800000Cu, hr_unpack, "reach", tag & 0xFFFF);
    }
}

// The aiming reticle smaller in third person (upstream 0.3.0, build 20261117-2300; third_person.cpp tp_chud_shrink):
// the weapon in hand (unit +0x34A its slot, +0x350 the four handles) names its chud definition in a tag reference of
// the class chdt. Reach's layout from its kit (ui\chud\assault_rifle): the scripting class a byte at +4, a collection's
// bitmap widgets at +0x98, a widget's placement data block at +0x38, the anchor a byte at +1 of a placement entry. The
// two sizes and the two enum values were read on the live game (his logs/tmp/tp12_chud_live.py, Nov 17). (custom, Nov
// 24, owner: "only while third person is on") called only from hr_tp_apply: on foot with no scope up and the switch
// under Third person on, else everything is put back
struct tp_chud_layout { int coll, cls_at, cls_size, bitmaps_at, bitmap, state_at, place_at, anchor_at, anchor_size, cls, anchor; };
void tp_chud_forget();
void tp_chud_back();
void tp_chud_shrink(uint8_t* chud, uint8_t* (*unpack)(uint32_t), const tp_chud_layout& L);
static const int HR_CHUD_COLL = 0xDC, HR_CHUD_BITMAP = 0x9C, HR_CHUD_CLASS = 2, HR_CHUD_ANCHOR = 17;
static const tp_chud_layout HR_CHUD = {HR_CHUD_COLL, 4, 1, 0x98, HR_CHUD_BITMAP, -1, 0x38, 1, 1, HR_CHUD_CLASS, HR_CHUD_ANCHOR};
static uint32_t gr_ret_tags[8];
static int gr_ret_n;
static uint8_t* gr_ret_base;

static void hr_reticle_forget() { tp_chud_forget(); gr_ret_n = 0; }   // (the tags are not where they were: unwritten)

static void hr_reticle(uint8_t* tls, uint8_t* o) {
    uint8_t* base = nullptr;
    __try { base = *(uint8_t**)(g_hr + HR_TAG_BASES); } __except (EXCEPTION_EXECUTE_HANDLER) { return; }
    if (base != gr_ret_base) { hr_reticle_forget(); gr_ret_base = base; }
    if (!o) {
        if (gr_ret_n) { tp_chud_back(); gr_ret_n = 0; }
        return;
    }
    __try {
        uint8_t* table = *(uint8_t**)(g_hr + HR_TAG_TABLE);
        uint8_t cur = o[0x34A];
        uint8_t* w = cur < 4 ? hr_object(tls, *(uint32_t*)(o + 0x350 + 4 * cur)) : nullptr;
        if (!w || !table || HR_CHUD_BITMAP <= 0 || HR_CHUD_COLL <= 0) return;
        uint32_t tag = *(uint32_t*)w;
        for (int i = 0; i < gr_ret_n; i++) if (gr_ret_tags[i] == tag) return;
        if (gr_ret_n == 8) { tp_chud_back(); gr_ret_n = 0; }   // (more weapons than the list holds: start over)
        gr_ret_tags[gr_ret_n++] = tag;
        uint8_t* def = hr_unpack(*(uint32_t*)(table + 4 + (size_t)(tag & 0xFFFF) * 8));
        for (int k = 0; k < 0x1800; k += 4) {
            uint32_t chud = *(uint32_t*)(def + k + 0xC);
            if (*(uint32_t*)(def + k) != 'chdt' || chud == 0xFFFFFFFFu) continue;
            tp_chud_shrink(hr_unpack(*(uint32_t*)(table + 4 + (size_t)(chud & 0xFFFF) * 8)), hr_unpack, HR_CHUD);
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
}

// (custom, Nov 24) each tick: a new match (the tick count back down) puts the pieces back while the tags are where they
// were (the same map's tags kept would otherwise be made smaller again at every match and never put back; his dropped
// the list), and drops the list unwritten when they moved
static void hr_reticle_tick(uint32_t tick) {
    static uint32_t last;
    if (tick < last) hr_reticle(nullptr, nullptr);
    last = tick;
}

static int hr_free_slot() {
    for (int i = 0; i < HB_MAX_PLAYERS; i++) if (g_shm->bot_player_index[i] < 0) return i;
    return -1;
}

// a weapon lying at a bot's feet: object entry +4 type (2 = weapon, FUN_18005030c), object +0x1B4 = -1 (the weapon
// pickup's own test, FUN_180050620: ghidra/hr_interactions.c), +0x44 position. The nearest within 0.6 units across
// (the bot stands on its spot; the game's own pickup reach was not measured, so not more than that). Not +0x14 = -1
// as before (s71 and older): on a CTF flag it names the last player killed for 5 s after every death (Boardwalk
// CTF), so no bot could take a flag for 5 s after any death a vehicle by a bot (object entry +4 type 1): the nearest
// within 3 units across and 2 up or down, top level (parent NONE: a Warthog, a Ghost, a standalone turret), or with
// turret, a vehicle riding on one (the Warthog's chaingun, the Falcon's side guns: their own vehicles, at the
// parent's place). For the enter-seat interaction (the player: bots never got into vehicles; a bot's interaction
// slots are empty, so its Use press entered nothing)
static uint32_t hr_near_vehicle(uint8_t* tls, uint8_t* unit, bool turret) {
    uint8_t* hdr = *(uint8_t**)(tls + 0x10);
    uint8_t* ents = hdr ? *(uint8_t**)(hdr + 0x50) : nullptr;
    if (!ents || !unit) return 0xFFFFFFFFu;
    const float* me = (const float*)(unit + 0x44);
    uint32_t best = 0xFFFFFFFFu;
    float bd = 3.0f * 3.0f;
    for (int i = 0, mx = *(int32_t*)(hdr + 0x2C); i < mx; i++) {
        uint8_t* e = ents + (size_t)i * 0x18;
        uint8_t* o = *(uint8_t**)(e + 0x10);
        if (!*(uint16_t*)e || e[4] != 1 || !o) continue;
        uint32_t parent = *(uint32_t*)(o + 0x14);
        if ((parent != 0xFFFFFFFFu) != turret) continue;
        if (o[0x138] & 4) continue;      // destroyed (damage flags bit 2: object_get_health reads 0, ghidra/hr_object_get_health.c)
        const float* p = (const float*)(o + 0x44);
        float px = p[0], py = p[1], pz = p[2];
        if (turret) {
            uint8_t* po = hr_object(tls, parent);
            if (!po || (po[0x138] & 4)) continue;   // (the gun on a wreck)
            const float* b = (const float*)(po + 0x44);
            if (fabsf(px) < 3.0f && fabsf(py) < 3.0f) { px += b[0]; py += b[1]; pz += b[2]; }   // (at its marker)
        }
        float dx = px - me[0], dy = py - me[1], dz = pz - me[2], d2 = dx * dx + dy * dy;
        if (d2 < bd && dz > -2.0f && dz < 2.0f) { bd = d2; best = (uint32_t)*(uint16_t*)e << 16 | (uint32_t)i; }
    }
    return best;
}

// the weapon lying in reach that a bot's Use takes (shared.h hb_pick_loose: the one its view is on, else the nearest
// within 0.6 u), for the view it sends this tick
static uint32_t hr_loose_weapon(uint8_t* tls, uint8_t* unit, float yaw, float pitch) {
    uint8_t* hdr = *(uint8_t**)(tls + 0x10);
    uint8_t* ents = hdr ? *(uint8_t**)(hdr + 0x50) : nullptr;
    if (!ents || !unit) return 0xFFFFFFFFu;
    const float* me = (const float*)(unit + 0x44);
    float pos[32][3];
    uint32_t handle[32];
    int n = 0;
    for (int i = 0, mx = *(int32_t*)(hdr + 0x2C); i < mx; i++) {
        uint8_t* e = ents + (size_t)i * 0x18;
        uint8_t* o = *(uint8_t**)(e + 0x10);
        if (!*(uint16_t*)e || e[4] != 2 || !o || *(int32_t*)(o + 0x1B4) != -1) continue;
        const float* p = (const float*)(o + 0x44);
        float px = p[0], py = p[1], pz = p[2];
        uint32_t parent = *(uint32_t*)(o + 0x14);
        if (parent != 0xFFFFFFFFu && ((int)(parent & 0xFFFF) >= mx ||
                                      !hb_loose_parent_ok(ents[(size_t)(parent & 0xFFFF) * 0x18 + 4]))) continue;
        uint8_t* po = parent != 0xFFFFFFFFu && fabsf(px) < 2.0f && fabsf(py) < 2.0f ? hr_object(tls, parent) : nullptr;
        if (po) {   // riding a marker (Oddball's ball on its spawn reads 0, 0, 0.2 under it): the marker's place plus that
            const float* b = (const float*)(po + 0x44);
            px += b[0]; py += b[1]; pz += b[2];
        }
        float dx = px - me[0], dy = py - me[1], dz = pz - me[2];
        if (n < 32 && dx * dx + dy * dy <= 1.0f && dz > -1.0f && dz < 1.0f) {
            pos[n][0] = px; pos[n][1] = py; pos[n][2] = pz;
            handle[n++] = (uint32_t)*(uint16_t*)e << 16 | (uint32_t)i;
        }
    }
    int k = hb_pick_loose(pos, n, me, yaw, pitch);
    return k >= 0 ? handle[k] : 0xFFFFFFFFu;
}

// the game's own Armory (ghidra/hr_armory_catalog.c, hr_appearance_set.c, hr_armor_regions.c; prologues checked live):
// per slot an item count (FUN_180242ebc), the n-th item's id (FUN_180242f28 -> slot, item), the item's record
// (FUN_180242f9c: +0x1C its variant count) and "put this item on" (FUN_180243738: writes the item's region
// permutations into an appearance block, as the Armory screen does). A bot's armor = a random catalog pick per slot:
// legal by construction, no guessed byte values. The appearance block is the configuration's client part (+0x20)
static const uintptr_t HR_ARMORY_COUNT = 0x242EBC, HR_ARMORY_ITEM_ID = 0x242F28, HR_ARMORY_ITEM = 0x242F9C,
                       HR_ARMORY_APPLY = 0x243738;
typedef int(__fastcall* hr_armory_count_fn)(char slot);
typedef char*(__fastcall* hr_armory_item_id_fn)(char* out, char slot, char index);
typedef uint8_t*(__fastcall* hr_armory_item_fn)(uint32_t id);
typedef void(__fastcall* hr_armory_apply_fn)(uint32_t id, uint8_t* appearance);

// the Armory catalog as the game has it, once a session in the log: per slot each item's raw index, variant count
// and first word (likely its name's string id). For telling the original items from MCC's additions (Original
// Experience): the variant counts are matched against MCC's own item list (its exe names each item: MarkVB Base, UA,
// UAHUL = one item with 3 variants). Not matched yet: needs this log from a live session
static void hr_log_catalog() {
    static bool done = false;
    if (done) return;
    done = true;
    for (int slot = 0; slot < 13; slot++) {
        char line[2048];
        int n = ((hr_armory_count_fn)(g_hr + HR_ARMORY_COUNT))((char)slot), at = 0;
        at += sprintf_s(line + at, sizeof line - at, "reach armory slot %d: %d items:", slot, n);
        for (int i = 0; i < n && i < 64 && at < (int)sizeof line - 32; i++) {
            char id2[4] = {-1, -1, 0, 0};
            ((hr_armory_item_id_fn)(g_hr + HR_ARMORY_ITEM_ID))(id2, (char)slot, (char)i);
            uint8_t* item = ((hr_armory_item_fn)(g_hr + HR_ARMORY_ITEM))((uint8_t)id2[0] | (uint32_t)(uint8_t)id2[1] << 8);
            at += sprintf_s(line + at, sizeof line - at, " %d:%d:%08x", (uint8_t)id2[1], item ? *(int32_t*)(item + 0x1C) : -1,
                            item ? *(uint32_t*)item : 0);
        }
        logf("%s", line);
    }
    // what each item's variants write into an appearance block, by the game's own equip on a scratch block (bytes that
    // differ from the fill): the profile view's 3D Reach bots wear the pieces those values name (tools/armory_tables.py)
    for (int slot = 0; slot < 13; slot++) {
        int n = ((hr_armory_count_fn)(g_hr + HR_ARMORY_COUNT))((char)slot);
        for (int i = 0; i < n && i < 64; i++) {
            char id2[4] = {-1, -1, 0, 0};
            ((hr_armory_item_id_fn)(g_hr + HR_ARMORY_ITEM_ID))(id2, (char)slot, (char)i);
            if (id2[0] == -1 || id2[1] == -1) continue;
            uint32_t id = (uint8_t)id2[0] | (uint32_t)(uint8_t)id2[1] << 8;
            uint8_t* item = ((hr_armory_item_fn)(g_hr + HR_ARMORY_ITEM))(id);
            int variants = item ? *(int32_t*)(item + 0x1C) : 0;
            char line[4096];
            int at = sprintf_s(line, "reach armory map slot %d item %d raw %d:", slot, i, (uint8_t)id2[1]);
            for (int v = 0; v < variants && v < 64 && at < (int)sizeof line - 160; v++) {
                uint8_t scratch[0x80];
                memset(scratch, 0xEE, sizeof scratch);
                __try { ((hr_armory_apply_fn)(g_hr + HR_ARMORY_APPLY))(id | (uint32_t)v << 16, scratch); }
                __except (EXCEPTION_EXECUTE_HANDLER) { at += sprintf_s(line + at, sizeof line - at, " v%d[fault]", v); continue; }
                at += sprintf_s(line + at, sizeof line - at, " v%d[", v);
                for (int b = 0; b < 0x80 && at < (int)sizeof line - 16; b++)
                    if (scratch[b] != 0xEE) at += sprintf_s(line + at, sizeof line - at, "%x=%d ", b, scratch[b]);
                at += sprintf_s(line + at, sizeof line - at, "]");
            }
            logf("%s", line);
        }
    }
}

static void hr_roll_armor(uint8_t* cfg, uint32_t seed, uint32_t slots, uint32_t none) {
    hr_log_catalog();
    // slot 12 is the Firefight voice (HREK ui/supply_depot.cookie_purchase_globals: 12 voices), not armor: its equip
    // faulted on every roll (s104 log, "reach armor roll faulted" x30), so never from an older mask either. Slot 12 is
    // the last one rolled: the picks of slots 0-11 do not change
    slots &= ~(1u << 12);
    none &= ~(1u << 12);
    uint32_t x = seed ? seed : 0x9E3779B9u;
    for (int slot = 0; slot < 13; slot++)          // "none" first: the catalog's first item, raw (no hidden-item skip)
        if (none & (1u << slot)) ((hr_armory_apply_fn)(g_hr + HR_ARMORY_APPLY))((uint32_t)slot, cfg + 0x20);
    for (int slot = 0; slot < 13; slot++) {
        if (!(slots & (1u << slot))) continue;
        int n = ((hr_armory_count_fn)(g_hr + HR_ARMORY_COUNT))((char)slot);
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        if (n < 1) continue;
        char id2[4] = {-1, -1, 0, 0};
        ((hr_armory_item_id_fn)(g_hr + HR_ARMORY_ITEM_ID))(id2, (char)slot, (char)(x % (uint32_t)n));
        if (id2[0] == -1 || id2[1] == -1) continue;
        uint32_t id = (uint8_t)id2[0] | (uint32_t)(uint8_t)id2[1] << 8;
        uint8_t* item = ((hr_armory_item_fn)(g_hr + HR_ARMORY_ITEM))(id);
        int variants = item ? *(int32_t*)(item + 0x1C) : 0;
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        uint32_t v = variants > 0 ? x % (uint32_t)variants : 0;
        ((hr_armory_apply_fn)(g_hr + HR_ARMORY_APPLY))(id | v << 16, cfg + 0x20);
    }
}

// (custom, Nov 12) the game's own player add, queued for a bot so a joined machine makes its player too (botcore.ini
// netbots=, off by default; docs/REACH_NETWORK_PLAYERS_2026-11-12.md). A friend who joined saw the bots' bodies with no
// player behind them (no team, no animation): hr_add_bot makes the player on the host only, and the host sends player
// adds only for the session's members (its sender FUN_1803aafa4). This does what that sender does for one record:
// encode it (FUN_1803c7ce0) into a bit stream, take a simulation queue entry of type 9 ("player update",
// FUN_1803c414c), copy the bytes in and queue it (FUN_1803c4290). Every machine applies the queue, the host too: there
// the slot is already this bot's, with its identifier, so the add does nothing (FUN_1804192c4: flags bit 1 is clear).
// The record (0xB8 bytes): +0 index, +4 player identifier, +0xC type (3 = add), +0x10 machine (6 bytes), +0x18
// controller, +0x1C user, +0x20 no machine, +0x21 the add's flag (player_new_at's third argument, 0 for our bots),
// +0x28 the configuration's 0x80 bytes from +0x20. A machine holds at most 4 players (2-bit controller and user, each
// used once per machine): netbots=2 puts bot slots 0..2 on the host's machine as controller/user 1..3, the rest and
// netbots=1 have no machine. Sent only when the host's own sender would send (the same session checks), and kept for
// up to 600 ticks while it can't be.
extern uint32_t g_playback;                     // botcore.cpp: a Theater film is running (no brain)
// game globals (TLS +0x48): +0x1DA is 1 while a Theater film plays (0 in a match, whose +0x1DB is 1: recording); the
// options before it are the same in a match and in its film (dumps, tools/globals_dump.py): the film key
static const size_t HR_GG_PLAYBACK = 0x1DA, HR_GG_OPTIONS = 0x1D0, HR_GG_TICKS = 0x1F0EC;
extern uint32_t g_netbots;                      // botcore.cpp (botcore.ini netbots=)
static const uintptr_t HR_PU_ENCODE = 0x3C7CE0, HR_BS_BEGIN = 0xDCD48, HR_BS_FINISH = 0xDBB2C, HR_SQ_ALLOC = 0x3C414C,
                       HR_SQ_INSERT = 0x3C4290, HR_SQ_QUEUE = 0x4E0E908, HR_SESSION = 0x4E0E910,
                       HR_SESS_FLAG = 0x2A1FD40, HR_SESS_MODE = 0x2A1FD48;
static const size_t HR_PU_RECORD = 0xB8;
typedef void(__fastcall* hr_pu_encode_fn)(uint8_t* stream, const uint8_t* record);
typedef void(__fastcall* hr_bs_begin_fn)(uint8_t* stream, int mode);
typedef void(__fastcall* hr_bs_finish_fn)(uint8_t* stream);
typedef void(__fastcall* hr_sq_alloc_fn)(uint8_t* queue, int type, int bytes, uint8_t** out);
typedef void(__fastcall* hr_sq_insert_fn)(uint8_t* queue, uint8_t* element);
static uint8_t g_hr_net_rec[HB_MAX_PLAYERS][HR_PU_RECORD];   // by player index
static uint32_t g_hr_net_due[HB_MAX_PLAYERS];                // the game tick it was made at; 0 = nothing to send
static int g_hr_net_why[HB_MAX_PLAYERS];                     // the last reason it was not sent (logged on a change)

static bool hr_net_code_ok() {                  // this haloreach.dll's code is the one read (first bytes, the dll on file)
    static const struct { uintptr_t rva; uint8_t b[6]; } want[] = {
        { HR_PU_ENCODE, { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48 } }, { HR_BS_BEGIN, { 0x45, 0x33, 0xC0, 0x89, 0x51, 0x18 } },
        { HR_BS_FINISH, { 0x44, 0x8B, 0x51, 0x30, 0x4C, 0x8B } }, { HR_SQ_ALLOC, { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x57 } },
        { HR_SQ_INSERT, { 0x8B, 0x41, 0x10, 0x83, 0xF8, 0x02 } } };
    for (const auto& w : want) if (memcmp(g_hr + w.rva, w.b, sizeof w.b)) return false;
    return true;
}

// 0 queued; else why not: 1 not this build's code, 2 the session is not sending players now, 3 a film, 4 the stream
// overflowed, 5 no queue entry
static int hr_net_send(const uint8_t* rec) {
    if (!hr_net_code_ok()) return 1;
    uint8_t* sess = *(uint8_t**)(g_hr + HR_SESSION);
    uint8_t* s18 = sess ? *(uint8_t**)(sess + 0x18) : nullptr;
    if (!s18 || (uint32_t)(*(int32_t*)(s18 + 0x60EF8) - 4) > 5 || !g_hr[HR_SESS_FLAG]) return 2;
    int32_t mode = *(int32_t*)(g_hr + HR_SESS_MODE);
    if (mode != 0x10 && mode != 3) return 2;
    uint8_t* queue = *(uint8_t**)(g_hr + HR_SQ_QUEUE);
    if (!queue) return 2;
    int32_t qs = *(int32_t*)(queue + 0x10);
    if (qs == 2 || (uint32_t)(qs - 4) <= 2) return 2;
    if (g_playback) return 3;
    uint8_t buf[0x400] = {}, stream[0x200] = {};    // the sender's own sizes: 0x400 bytes (its stream: 0xD0)
    *(uint8_t**)(stream + 0) = buf;
    *(uint8_t**)(stream + 8) = buf + sizeof buf;
    *(int32_t*)(stream + 0x10) = sizeof buf;
    *(int32_t*)(stream + 0x14) = 1;
    ((hr_bs_begin_fn)(g_hr + HR_BS_BEGIN))(stream, 0);
    *(int32_t*)(stream + 0x14) = 1;
    ((hr_bs_begin_fn)(g_hr + HR_BS_BEGIN))(stream, 1);
    ((hr_pu_encode_fn)(g_hr + HR_PU_ENCODE))(stream, rec);
    ((hr_bs_finish_fn)(g_hr + HR_BS_FINISH))(stream);
    int bytes = (*(int32_t*)(stream + 0x20) + *(int32_t*)(stream + 0x30) + 7) / 8;
    if (stream[0x1C] || *(int32_t*)(stream + 0x24) > *(int32_t*)(stream + 0x10) * 8 || bytes <= 0 || bytes > (int)sizeof buf)
        return 4;
    uint8_t* el = nullptr;
    ((hr_sq_alloc_fn)(g_hr + HR_SQ_ALLOC))(queue, 9, bytes, &el);
    if (!el || !*(uint8_t**)(el + 0x10)) return 5;
    memcpy(*(uint8_t**)(el + 0x10), buf, (size_t)bytes);
    ((hr_sq_insert_fn)(g_hr + HR_SQ_INSERT))(queue, el);
    logf("netbots: player add queued for index %d (%d bytes, machine %s)", *(int32_t*)rec, bytes,
         rec[0x20] ? "none" : "the host's");
    return 0;
}

// the record for a bot just made at index (its configuration as passed to player_new_at); sent from the next tick
static void hr_net_add(uint8_t* tls, int index, int slot, const uint8_t* cfg) {
    if ((g_netbots != 1 && g_netbots != 2) || index < 0 || index >= HB_MAX_PLAYERS) return;
    uint8_t* p = hr_player(tls, index);
    uint8_t* gg = *(uint8_t**)(tls + 0x48);
    if (!p || !gg) return;
    uint8_t* r = g_hr_net_rec[index];
    memset(r, 0, HR_PU_RECORD);
    *(int32_t*)(r + 0) = index;
    memcpy(r + 4, p + 8, 8);                          // its identifier as the player has it (config +0x16)
    *(int32_t*)(r + 0xC) = 3;
    if (g_netbots == 2 && slot < 3) {                 // the host's machine (player 0's, as the bot's +0x14), 1..3
        memcpy(r + 0x10, hr_player(tls, 0) + 0x14, 6);
        *(int32_t*)(r + 0x18) = slot + 1;
        *(int32_t*)(r + 0x1C) = slot + 1;
    } else {
        r[0x20] = 1;
        *(int32_t*)(r + 0x18) = -1;
        *(int32_t*)(r + 0x1C) = -1;
    }
    memcpy(r + 0x28, cfg + 0x20, 0x80);
    g_hr_net_due[index] = *(uint32_t*)(gg + HR_GG_TICKS) | 1;
    g_hr_net_why[index] = 0;
}

// each tick: send what is due; give up after 600 ticks (a new match's clock restarts below it: dropped too). Reasons 1
// (other code), 3 (a film) and 9 (a fault) end it at once
static void hr_net_pump(uint8_t* gg) {
    if (!gg) return;
    uint32_t now = *(uint32_t*)(gg + HR_GG_TICKS);
    for (int i = 0; i < HB_MAX_PLAYERS; i++) {
        uint32_t due = g_hr_net_due[i];
        if (!due) continue;
        if (now < (due & ~1u) || now - (due & ~1u) > 600) {
            logf("netbots: player add for index %d dropped after 600 ticks (last reason %d)", i, g_hr_net_why[i]);
            g_hr_net_due[i] = 0;
            continue;
        }
        int why = 9;
        __try { why = hr_net_send(g_hr_net_rec[i]); }
        __except (EXCEPTION_EXECUTE_HANDLER) { why = 9; }
        if (why && why != g_hr_net_why[i]) logf("netbots: player add for index %d not sent: reason %d", i, why);
        if (why == 0 || why == 1 || why == 3 || why == 9) g_hr_net_due[i] = 0;    // sent, or never will be
        g_hr_net_why[i] = why;
    }
}

// (custom, Nov 15) netbots=3: the first three bots join the session's membership, which the host sends to every
// machine ("membership-update", registered at FUN_180427e93). Each machine then makes its game players from its own
// copy (the diff FUN_18041f510 -> type-9 records -> FUN_1804192c4). The queued adds of netbots=1/2 stayed on the host:
// the friend's game never made the bots (docs/REACH_NETWORK_PLAYERS_2026-11-12.md, "The session membership").
// The session S = *(*(0x184e0e910) + 0x18), its membership M = S + 0x30; S offsets:
// - +0x40 the host's peer, +0x4464 this machine's
// - peers of 0x158 from +0x60: +0x1A0 the peer's player count, +0x1A4 + user * 4 its user slot -> player index
//   (4 slots: the host keeps slot 0)
// - +0x173C players mask, players of 0xB0 from +0x1740: +4 identifier, +0xC peer, +0x10 user slot, +0x1C the
//   record's "user" (0 for the owner's), +0x20 the 0x80-byte configuration
// - +0x2240 join numbers, +0x38 and +0x4468 update numbers
// As the game's own add FUN_18039d620 does, but at the bot's own index (so the host's diff finds the slot already
// that bot's, with its identifier, and its add is refused: the bot stays as hr_add_bot made it, no split screen):
// FUN_18039d8a8 fills the entry, then the configuration, the join and update numbers, and FUN_1803fa3d8 marks the
// membership changed. (The add's FUN_18000d6b8, MCC's online session, is left out of this test.) Host only.
static const uintptr_t HR_MB_FILL = 0x39D8A8, HR_MB_REMOVE = 0x39D7F8, HR_MB_DIRTY = 0x3FA3D8, HR_MB_LOCALDROP = 0x394D48;
typedef void(__fastcall* hr_mb_fill_fn)(uint8_t* m, int index, const uint64_t* id, int peer, int user, int join, char flag);
typedef void(__fastcall* hr_mb_remove_fn)(uint8_t* m, int index);
typedef char(__fastcall* hr_mb_dirty_fn)(uint8_t* obj, int a, int b, int c, uint64_t d);
static volatile ULONGLONG g_hr_tick_ms;          // the last players update (a match is ticking)
long report_results_built();                       // report.cpp: MCC's post-game results built so far (-1: unknown)
static volatile long g_hr_results_at_add = -1;    // that count when this match's last bot member was made

static bool hr_mb_code_ok() {
    static const struct { uintptr_t rva; uint8_t b[6]; } want[] = {
        { HR_MB_FILL, { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48 } }, { HR_MB_REMOVE, { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x57 } },
        { HR_MB_DIRTY, { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x57 } },
        { 0x39D0AC /* HR_PEER_REMOVE */, { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48 } } };
    for (const auto& w : want) if (memcmp(g_hr + w.rva, w.b, sizeof w.b)) return false;
    return true;
}
static bool hr_mb_is_bot(const uint8_t* s, int index) {
    return index >= 0 && index < HB_MAX_PLAYERS && ((*(uint32_t*)(s + 0x173C) >> index) & 1) &&
           (*(uint64_t*)(s + 0x1744 + (size_t)index * 0xB0) >> 32) == 0xB07B07B0u;
}

// a live bot of this match (hr_add_bot's list)
static bool hr_mb_current(uint8_t* tls, int index) {
    if (!tls || !hr_live(tls, index)) return false;
    for (int k = 0; k < HB_MAX_PLAYERS; k++) if (g_shm->bot_player_index[k] == index) return true;
    return false;
}

// (netbots=4) bots share the host peer's user slots 1..3. The game's remove (FUN_18039d950) clears the peer's
// slot -> player entry of the removed member's slot even when another member still has that slot: pointed back at
// one that does, so the game's own drop after the match (FUN_180394d48 reads that entry) still finds the bots
static void hr_mb_remove_bot(uint8_t* s, int index) {
    const uint8_t* e = s + 0x1740 + (size_t)index * 0xB0;
    int peer = *(int32_t*)(e + 0xC), user = *(int32_t*)(e + 0x10);
    ((hr_mb_remove_fn)(g_hr + HR_MB_REMOVE))(s + 0x30, index);
    if (peer < 0 || peer > 16 || user < 0 || user > 3) return;
    int32_t* map = (int32_t*)(s + 0x1A4 + (size_t)peer * 0x158);
    if (map[user] != -1) return;
    for (int j = 0; j < HB_MAX_PLAYERS; j++) {
        const uint8_t* o = s + 0x1740 + (size_t)j * 0xB0;
        if (hr_mb_is_bot(s, j) && *(int32_t*)(o + 0xC) == peer && *(int32_t*)(o + 0x10) == user) { map[user] = j; break; }
    }
}

// bot members that are no live bot of this match (all: every bot member)
static int hr_mb_sweep(uint8_t* tls, uint8_t* s, bool all) {
    int n = 0;
    for (int j = 0; j < HB_MAX_PLAYERS; j++) {
        if (!hr_mb_is_bot(s, j) || (!all && hr_mb_current(tls, j))) continue;
        hr_mb_remove_bot(s, j);
        n++;
    }
    return n;
}

// (custom, Nov 17) netbots=5, an experiment: stand-in machines for bots past the third. A machine holds 4 players
// (the player record keeps the user in 2 bits; netbots=4, sharing the host's machine, kicked a joined friend twice), so
// bots 4.. go on made-up peers of the membership, 4 each, from peer 16 down. A peer entry (S + 0x60 + p * 0x158): +0
// its network address, whose hash is the machine id (FUN_1803a922c), +8/+0xC/+0x10 as FUN_18039cf80 sets them, +0x18
// its properties, +0x138, +0x140 player count, +0x144 its 4 user slots; S+0x58 the peer count, S+0x5C the mask, S +
// 0x446C + p * 12 the observer (connection; none here: -1, as FUN_18039d0ac leaves a removed peer). The host's own
// entry is the template, with address and +0x138 0xB07B07B0'000000xx. Made without FUN_18039cf80, so this machine opens
// no connection to it. A joined machine will (FUN_18039e47c -> FUN_18039cf80 -> FUN_1803f6fc0) and fail: what it does
// then is what this test finds out. Removed with its bots at the match's end. Host only, the match only
static const uintptr_t HR_PEER_REMOVE = 0x39D0AC;
typedef void(__fastcall* hr_peer_remove_fn)(uint8_t* m, int peer);
static bool hr_peer_standin(const uint8_t* s, int p) {
    return p >= 0 && p <= 16 && ((*(uint32_t*)(s + 0x5C) >> p) & 1) &&
           (*(uint64_t*)(s + 0x60 + (size_t)p * 0x158) >> 32) == 0xB07B07B0u;
}
static int hr_peer_make(uint8_t* s, int host, int k) {   // stand-in k (0, 1, 2): its peer index, or -1
    int p = 16 - k;
    if (hr_peer_standin(s, p)) return p;
    if ((*(uint32_t*)(s + 0x5C) >> p) & 1) { logf("netpeers: peer %d is a real machine's: no stand-in %d", p, k); return -1; }
    uint8_t* pe = s + 0x60 + (size_t)p * 0x158;
    memcpy(pe, s + 0x60 + (size_t)host * 0x158, 0x158);
    uint64_t addr = 0xB07B07B000000000ull | (uint64_t)(0x10 + k);
    *(uint64_t*)pe = addr;
    *(uint64_t*)(pe + 0x138) = addr;
    *(int32_t*)(pe + 0x140) = 0;
    for (int u = 0; u < 4; u++) *(int32_t*)(pe + 0x144 + 4 * u) = -1;
    *(uint64_t*)(s + 0x446C + (size_t)p * 12) = 0;
    *(int32_t*)(s + 0x4474 + (size_t)p * 12) = -1;
    *(int32_t*)(s + 0x4470 + (size_t)p * 12) = -1;
    *(uint32_t*)(s + 0x5C) |= 1u << p;
    ++*(int32_t*)(s + 0x58);
    logf("netpeers: stand-in machine %d is peer %d (address %016llx)", k, p, (unsigned long long)addr);
    return p;
}
// the stand-ins without bots (all: every stand-in, its bots first)
static int hr_peer_clear(uint8_t* s, bool all) {
    int n = 0;
    for (int p = 0; p <= 16; p++) {
        if (!hr_peer_standin(s, p)) continue;
        bool has = false;
        for (int j = 0; j < HB_MAX_PLAYERS; j++) {
            if (!((*(uint32_t*)(s + 0x173C) >> j) & 1) || *(int32_t*)(s + 0x1740 + (size_t)j * 0xB0 + 0xC) != p) continue;
            if (all && hr_mb_is_bot(s, j)) hr_mb_remove_bot(s, j);
            else has = true;
        }
        if (has) continue;
        ((hr_peer_remove_fn)(g_hr + HR_PEER_REMOVE))(s + 0x30, p);
        logf("netpeers: stand-in peer %d removed", p);
        n++;
    }
    if (n) {
        ((hr_mb_dirty_fn)(g_hr + HR_MB_DIRTY))(*(uint8_t**)(s + 0x30) + 0x59AA8, 0, 0, 0, 0);
        ++*(int32_t*)(s + 0x38);
        ++*(int32_t*)(s + 0x4468);
    }
    return n;
}

static void hr_mb_add(uint8_t* tls, int index, int slot, const uint8_t* cfg) {
    // netbots=3: the first three bots (user slots 1..3); 5: also bots 4.. on stand-in machines (above). Every machine
    // makes a game player for a member only if no player of that machine has the member's record "user" (entry +0x1C)
    // yet (FUN_18041f510, the members -> players diff), and the player record keeps it in 2 bits
    if ((g_netbots != 3 && g_netbots != 5) || slot < 0 || (g_netbots == 3 && slot > 2) || slot >= HB_MAX_PLAYERS ||
        index < 0 || index >= HB_MAX_PLAYERS) return;
    if (!hr_mb_code_ok()) { logf("netmembers: not this haloreach.dll's code"); return; }
    uint8_t* so = *(uint8_t**)(g_hr + HR_SESSION);
    uint8_t* s = so ? *(uint8_t**)(so + 0x18) : nullptr;
    uint8_t* p = hr_player(tls, index);
    if (!s || !p) { logf("netmembers: no session for index %d", index); return; }
    int state = *(int32_t*)(s + 0x60EF8), host = *(int32_t*)(s + 0x40), peer = *(int32_t*)(s + 0x4464);
    if ((uint32_t)(state - 4) > 5 || peer < 0 || peer > 16 || host != peer) {
        logf("netmembers: index %d not added (state %d, host peer %d, this peer %d)", index, state, host, peer);
        return;
    }
    uint8_t* m = s + 0x30;
    if (int n = hr_mb_sweep(tls, s, false)) logf("netmembers: removed %d bot member(s) left from before", n);
    if (g_netbots == 5) hr_peer_clear(s, false);     // stand-ins left without bots
    int host_peer = peer;
    int user = slot + 1;
    if (slot > 2) {                                   // (netbots=5) bot 4..: a stand-in machine, user 0..3
        peer = hr_peer_make(s, host_peer, (slot - 3) / 4);
        if (peer < 0) return;
        user = (slot - 3) % 4;
    }
    int32_t* map = (int32_t*)(s + 0x1A4 + (size_t)peer * 0x158);
    auto person_at = [&](int u) {
        int o = map[u];
        return o >= 0 && o < HB_MAX_PLAYERS && ((*(uint32_t*)(s + 0x173C) >> o) & 1) && !hr_mb_is_bot(s, o);
    };
    if (person_at(user)) {
        logf("netmembers: index %d not added: member %d is a person", index, map[user]);
        return;
    }
    (void)host_peer;
    if ((*(uint32_t*)(s + 0x173C) >> index) & 1) {  // an earlier bot at this index goes; a person's slot is kept
        if (!hr_mb_is_bot(s, index)) { logf("netmembers: index %d not added: member %d is a person", index, index); return; }
        hr_mb_remove_bot(s, index);
        logf("netmembers: removed the old bot member %d", index);
    }
    if (map[user] >= 0 && hr_mb_is_bot(s, map[user])) {   // one bot a user slot
        logf("netmembers: removed the old bot member %d", map[user]);
        hr_mb_remove_bot(s, map[user]);
    }
    int ruser = user;                                 // the record's user
    uint64_t id = *(uint64_t*)(p + 8);                // its identifier as the player has it
    int join = *(int32_t*)(s + 0x2240);
    ((hr_mb_fill_fn)(g_hr + HR_MB_FILL))(m, index, &id, peer, user, join, *(int32_t*)(s + 0x24) == 2);
    *(int32_t*)(s + 0x2240) = (join + 1) & 0xFFFFF;
    uint8_t* e = s + 0x1740 + (size_t)index * 0xB0;
    memcpy(e + 0x20, cfg + 0x20, 0x80);             // its name, look and team, as passed to player_new_at
    *(int32_t*)(e + 0x1C) = ruser;                    // unique on this machine (the record's "user")
    // its team, where the host's team assignment reads and writes it (FUN_1803915a8: entry +0x72 the wanted team,
    // +0x99 the team it gets, +0x98 the index in free for all). The copy carried the host's: in the first run every
    // bot member came out team 0 (two of the three were on team 1)
    e[0x72] = cfg[0x98];
    e[0x98] = cfg[0x98];
    e[0x99] = cfg[0x98];
    ((hr_mb_dirty_fn)(g_hr + HR_MB_DIRTY))(*(uint8_t**)m + 0x59AA8, 0, 0, 0, 0);
    ++*(int32_t*)(s + 0x38);
    ++*(int32_t*)(s + 0x4468);
    g_hr_results_at_add = report_results_built();   // (the member guard: no results since = the match still runs)
    logf("netmembers: bot index %d is a member (peer %d, user slot %d, user %d, id %016llx, team %d)", index, peer, user,
         ruser, (unsigned long long)id, (int)(int8_t)cfg[0x98]);
}

// (custom, Dec 2) kickwatch, log only (the owner: "Yes, add logging"). His friends were kicked or black-screened after
// he changed their teams, or backed out of a Project Noble search and searched again (several games loading into
// Spire; his guess: the bots refilled the lobby while they were still in it, one player too many). botcore_pg65.log
// could not show it: that MCC run had no such game, and the session list's lines stop at 400. With netbots on, while
// haloreach.dll is hooked: every 250 ms (botcore's main loop) the Reach session's state, host, machines (peers) and
// members, one line with the time whenever any of them changes, and a line for each member or machine that comes or
// goes; and every call of the game's member and machine removals (FUN_18039d7f8, FUN_18039d0ac) with its callers
// ("botcore" = this mod). "FULL" marks 16 members; "NO SLOT" a real machine with no member while that is so. Reads only
static volatile LONG g_kw_lines;                     // (a cap: never floods the log)
static bool kw_line() { return InterlockedIncrement(&g_kw_lines) <= 4000; }
static void kw_time(char out[16]) {
    SYSTEMTIME t;
    GetLocalTime(&t);
    sprintf_s(out, 16, "%02u:%02u:%02u.%03u", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
}
static void kw_member(const uint8_t* s, int j, char* out, size_t cap) {
    const uint8_t* e = s + 0x1740 + (size_t)j * 0xB0;
    wchar_t name[17] = {};
    memcpy(name, e + 0x20, 32);                       // (the configuration's name, as hr_mb_add copies it)
    for (int k = 0; k < 16 && name[k]; k++) if (name[k] < 0x20) { name[k] = 0; break; }
    sprintf_s(out, cap, "member %d (%s \"%ls\", id %016llx, machine %d, user %d, team %d)", j,
              hr_mb_is_bot(s, j) ? "bot" : "person", name, (unsigned long long)*(const uint64_t*)(e + 4),
              *(const int32_t*)(e + 0xC), *(const int32_t*)(e + 0x10), (int)(int8_t)e[0x99]);
}
static const char* kw_kind(const uint8_t* s, int p) {
    return hr_peer_standin(s, p) ? "stand-in" : p == *(const int32_t*)(s + 0x40) ? "host" : "real";
}

static void hr_kw_tick() {
    if (!g_netbots || !g_hr) return;
    static ULONGLONG last;
    ULONGLONG now = GetTickCount64();
    if (now - last < 250) return;
    last = now;
    static bool had;                                  // a session at the last look
    static int w_state, w_host, w_me;
    static uint32_t w_peers, w_members, w_standin;
    static uint64_t w_id[HB_MAX_PLAYERS];
    static int32_t w_count[17];
    char tm[16];
    __try {
        uint8_t* so = *(uint8_t**)(g_hr + HR_SESSION);
        uint8_t* s = so ? *(uint8_t**)(so + 0x18) : nullptr;
        if (!s) {
            if (had && kw_line()) { kw_time(tm); logf("kickwatch %s: no Reach session", tm); }
            had = false;
            return;
        }
        int state = *(int32_t*)(s + 0x60EF8), host = *(int32_t*)(s + 0x40), me = *(int32_t*)(s + 0x4464);
        uint32_t peers = *(uint32_t*)(s + 0x5C) & 0x1FFFF, members = *(uint32_t*)(s + 0x173C) & 0xFFFF, standin = 0;
        uint64_t id[HB_MAX_PLAYERS] = {};
        int32_t count[17] = {};
        for (int j = 0; j < HB_MAX_PLAYERS; j++) if (members >> j & 1) id[j] = *(uint64_t*)(s + 0x1744 + (size_t)j * 0xB0);
        for (int p = 0; p <= 16; p++) {
            if (!(peers >> p & 1)) continue;
            count[p] = *(int32_t*)(s + 0x60 + (size_t)p * 0x158 + 0x140);
            if (hr_peer_standin(s, p)) standin |= 1u << p;
        }
        if (had && state == w_state && host == w_host && me == w_me && peers == w_peers && members == w_members &&
            !memcmp(id, w_id, sizeof id) && !memcmp(count, w_count, sizeof count))
            return;
        if (!kw_line()) return;
        kw_time(tm);
        int people = 0, bots = 0;
        for (int j = 0; j < HB_MAX_PLAYERS; j++) if (members >> j & 1) (hr_mb_is_bot(s, j) ? bots : people)++;
        char line[640];
        int at = sprintf_s(line, "kickwatch %s: session state %d, host machine %d, this machine %d, machines %05x, members "
                           "%04x: %d people + %d bots = %d of 16%s;", tm, state, host, me, peers, members, people, bots,
                           people + bots, people + bots >= HB_MAX_PLAYERS ? " FULL" : "");
        for (int p = 0; p <= 16 && at > 0 && at < (int)sizeof line - 48; p++)
            if (peers >> p & 1) at += sprintf_s(line + at, sizeof line - at, " m%d %s %d", p, kw_kind(s, p), count[p]);
        logf("%s", line);
        if (had) {
            for (int p = 0; p <= 16; p++) {
                bool now_in = peers >> p & 1, was_in = w_peers >> p & 1;
                if (now_in && !was_in) logf("kickwatch %s:   machine %d came (%s)", tm, p, kw_kind(s, p));
                if (!now_in && was_in) logf("kickwatch %s:   machine %d went (it was %s)", tm, p, w_standin >> p & 1 ? "a stand-in" : "real");
            }
            for (int j = 0; j < HB_MAX_PLAYERS; j++) {
                bool now_in = members >> j & 1, was_in = w_members >> j & 1;
                if (was_in && (!now_in || id[j] != w_id[j]))
                    logf("kickwatch %s:   member %d went (id %016llx, %s)", tm, j, (unsigned long long)w_id[j],
                         (w_id[j] >> 32) == 0xB07B07B0u ? "a bot" : "a person");
                if (now_in && (!was_in || id[j] != w_id[j])) {
                    char m[160];
                    kw_member(s, j, m, sizeof m);
                    logf("kickwatch %s:   %s came", tm, m);
                }
            }
        }
        for (int p = 0; p <= 16; p++) {                // a real machine whose person has no member
            if (!(peers >> p & 1) || (standin >> p & 1)) continue;
            bool has = false;
            for (int j = 0; j < HB_MAX_PLAYERS && !has; j++)
                has = (members >> j & 1) && *(int32_t*)(s + 0x1740 + (size_t)j * 0xB0 + 0xC) == p;
            if (!has)
                logf("kickwatch %s:   %s machine %d has no member%s", tm, kw_kind(s, p), p,
                     people + bots >= HB_MAX_PLAYERS ? ": NO SLOT (all 16 taken)" : "");
        }
        had = true;
        w_state = state; w_host = host; w_me = me; w_peers = peers; w_members = members; w_standin = standin;
        memcpy(w_id, id, sizeof id);
        memcpy(w_count, count, sizeof count);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        had = false;
        if (kw_line()) logf("kickwatch: the session was unreadable");
    }
}

// the game's member and machine removals, logged with their callers (then run as they were)
static const uintptr_t HR_KW_PEER_REMOVE = 0x39D0AC;   // (= HR_PEER_REMOVE; FUN_18039d7f8 is HR_MB_REMOVE)
typedef void(__fastcall* hr_kw_remove_fn)(uint8_t* m, int i);
static hr_kw_remove_fn o_kw_peer_remove, o_kw_mb_remove;
static uint8_t* g_hr_kw;                             // the haloreach.dll they are on

static void kw_callers(char* out, size_t cap) {
    void* f[5] = {};
    USHORT n = RtlCaptureStackBackTrace(2, 4, f, nullptr);   // (past this and the hook)
    HMODULE self = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       (LPCWSTR)&kw_callers, &self);
    int at = 0;
    out[0] = 0;
    for (USHORT i = 0; i < n && at >= 0 && at < (int)cap - 40; i++) {
        HMODULE m = nullptr;
        GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           (LPCWSTR)f[i], &m);
        if ((uint8_t*)m == g_hr_kw && m)
            at += sprintf_s(out + at, cap - at, " haloreach+%llx", (unsigned long long)((uint8_t*)f[i] - (uint8_t*)m));
        else if (m && m == self)
            at += sprintf_s(out + at, cap - at, " botcore+%llx", (unsigned long long)((uint8_t*)f[i] - (uint8_t*)m));
        else
            at += sprintf_s(out + at, cap - at, " %p", f[i]);
    }
}

static void __fastcall h_kw_mb_remove(uint8_t* m, int index) {
    __try {
        if (m && index >= 0 && index < HB_MAX_PLAYERS && kw_line()) {
            char tm[16], who[160], by[200];
            kw_time(tm);
            kw_member(m - 0x30, index, who, sizeof who);
            kw_callers(by, sizeof by);
            logf("kickwatch %s: the game removes %s, called from%s", tm, who, by);
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    o_kw_mb_remove(m, index);
}

static void __fastcall h_kw_peer_remove(uint8_t* m, int peer) {
    __try {
        if (m && peer >= 0 && peer <= 16 && kw_line()) {
            const uint8_t* s = m - 0x30;
            char tm[16], by[200];
            kw_time(tm);
            kw_callers(by, sizeof by);
            int on = 0;
            for (int j = 0; j < HB_MAX_PLAYERS; j++)
                on += ((*(const uint32_t*)(s + 0x173C) >> j) & 1) && *(const int32_t*)(s + 0x1740 + (size_t)j * 0xB0 + 0xC) == peer;
            logf("kickwatch %s: the game removes machine %d (%s, %d member(s) on it, %d of 16 members), called from%s", tm,
                 peer, kw_kind(s, peer), on, __popcnt(*(const uint32_t*)(s + 0x173C) & 0xFFFF), by);
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    o_kw_peer_remove(m, peer);
}

// (custom, Nov 15) netrelay, netbots=3/4: the bots' input to the joined machines. The member bots showed on a joined
// Xbox's scoreboard on the right team but still slid without animation: a joined machine moves and animates a remote
// player from that player's input (a 0x4C-byte action), which the host sends each tick, and the bots' never went out.
// The game's tick (FUN_1800575ac) builds the tick's input (FUN_1803aabd0 -> FUN_1803bff80, from each simulation player
// at world +0x100 + i * 0xE0), sends every player's to every joined machine but his own (FUN_1803ab59c ->
// FUN_1803c0804, world state 7/8 -> FUN_1803c16ec(world, mask, actions): FUN_180419b4c packs the action,
// FUN_1804212c0 queues it on each type-4 view's channel at view +0x10 + 0x63e0 +0x88 + i * 0x4C, bit i of +0x20),
// and only then runs the players update this hook sits on, where the bots' input is written. A joined machine takes
// a remote simulation player's action from that channel (FUN_180418a7c: state 4/5, bit +0x30). So the relay runs
// once more here, for the member bots only, with their input as written. world = *(0x184e0e908); its state at +0x10.
// A bot without a simulation player gets one by the game's own FUN_1803aa1b0, as player_new_at makes it. Host only
static const uintptr_t HR_SIM_RELAY = 0x3C16EC, HR_SIM_SLOT_ADD = 0x3AA1B0;
typedef void(__fastcall* hr_relay_fn)(uint8_t* world, uint32_t mask, uint8_t* actions);
typedef void(__fastcall* hr_slot_add_fn)(uint32_t player);
static uint32_t g_hr_relay_seen, g_hr_relay_tried;   // bots logged / given a simulation player, since the state changed
static int g_hr_relay_state = -2;

static void hr_net_relay(uint8_t* tls, uint8_t* actions) {
    if (g_netbots < 3 || !tls || !actions) return;
    static int code = -1;
    if (code < 0) {
        static const uint8_t rl[6] = { 0x48, 0x89, 0x5C, 0x24, 0x10, 0x55 }, sa[6] = { 0x48, 0x83, 0xEC, 0x28, 0x33, 0xD2 };
        code = !memcmp(g_hr + HR_SIM_RELAY, rl, 6) && !memcmp(g_hr + HR_SIM_SLOT_ADD, sa, 6);
        if (!code) logf("netrelay: not this haloreach.dll's code: the bots' input is not relayed");
    }
    if (!code) return;
    uint8_t* w = *(uint8_t**)(g_hr + HR_SQ_QUEUE);
    uint8_t* so = *(uint8_t**)(g_hr + HR_SESSION);
    uint8_t* s = so ? *(uint8_t**)(so + 0x18) : nullptr;
    if (!w || !s) return;
    int ws = *(int32_t*)(w + 0x10);
    bool host = *(int32_t*)(s + 0x40) == *(int32_t*)(s + 0x4464);
    static ULONGLONG last;                            // a new match (no tick for 3 s): logged again
    ULONGLONG now = GetTickCount64();
    if (now - last > 3000) g_hr_relay_state = -2;
    last = now;
    if (ws != g_hr_relay_state) {
        g_hr_relay_state = ws;
        g_hr_relay_seen = g_hr_relay_tried = 0;
        logf("netrelay: simulation state %d, %s", ws, (ws == 7 || ws == 8) && host ? "relaying the member bots' input"
                                                                                 : "no relay (not a hosted network game)");
    }
    if ((ws != 7 && ws != 8) || !host) return;
    if (g_netbots == 5) {                             // (the stand-in experiment: are they kept?)
        static uint32_t logged = 0;
        uint32_t st = 0;
        for (int q = 0; q <= 16; q++) if (hr_peer_standin(s, q)) st |= 1u << q;
        if (st != logged) {
            logf("netpeers: stand-in peers now %05x, all peers %05x, members %04x", st, *(uint32_t*)(s + 0x5C),
                 *(uint32_t*)(s + 0x173C));
            logged = st;
        }
    }
    uint32_t have = *(uint32_t*)(actions + 8), mask = 0;
    for (int i = 0; i < HB_MAX_PLAYERS; i++) {
        if (!((have >> i) & 1) || !hr_mb_is_bot(s, i)) continue;
        uint8_t* p = hr_player(tls, i);
        if (!p || *(uint16_t*)p == 0 || *(int32_t*)(p + 0x28) == -1) continue;   // no unit: nothing to send
        uint8_t* sp = w + 0x100 + (size_t)i * 0xE0;
        if (*(int32_t*)sp == -1) {
            if ((g_hr_relay_tried >> i) & 1) continue;
            g_hr_relay_tried |= 1u << i;
            ((hr_slot_add_fn)(g_hr + HR_SIM_SLOT_ADD))(((uint32_t)*(uint16_t*)p << 16) | (uint32_t)i);
            logf("netrelay: bot %d had no simulation player: %s", i, *(int32_t*)sp == -1 ? "not added" : "added");
            if (*(int32_t*)sp == -1) continue;
        }
        if ((*(uint32_t*)(sp + 4) & 0xFFFF) != (uint32_t)i) {
            if (!((g_hr_relay_tried >> i) & 1)) {
                g_hr_relay_tried |= 1u << i;
                logf("netrelay: bot %d's simulation player is player %08x, not relayed", i, *(uint32_t*)(sp + 4));
            }
            continue;
        }
        mask |= 1u << i;
        if (!((g_hr_relay_seen >> i) & 1)) {
            g_hr_relay_seen |= 1u << i;
            int views = 0;
            for (int k = 0; k < 16; k++) {
                uint8_t* v = *(uint8_t**)(w + 0x80 + (size_t)k * 8);
                if (v && *(int32_t*)(v + 4) == 4) views++;
            }
            logf("netrelay: relaying bot %d's input to %d joined machine(s) (simulation player state %d)", i, views,
                 *(int32_t*)(sp + 8));
        }
    }
    if (mask) ((hr_relay_fn)(g_hr + HR_SIM_RELAY))(w, mask, actions + 0x10);
}

// (Nov 19, the owner: "what the service record shows as my armor, is not correct ... All the other bots are correct
// but not mine") the player's own look as MCC set it: player 0's configuration as they joined (the one every bot starts
// from), saved to <bin>\service_record\my_look_reach.txt whenever it changes. Its bytes are the same fields a bot's look
// writes (maps/_looks/reach.json "at": the colours at 0x49 / 0x4A, the body at 0x4C, each armor slot's byte), so the
// Service Record decodes them as it does a bot's (brain/looks.py armory_from_config) instead of making a look up from
// the name. The name (+0x20, 16 UTF-16 characters) and service tag (+0x64, 4) say whose it is.
static void hr_save_my_look(const uint8_t* cfg) {
    static uint8_t last[HR_CONFIG];
    static bool saved;
    if (saved && !memcmp(last, cfg, HR_CONFIG)) return;
    wchar_t dir[MAX_PATH];
    HMODULE self = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       (LPCWSTR)&hr_save_my_look, &self);
    if (!GetModuleFileNameW(self, dir, MAX_PATH)) return;
    if (wchar_t* sl = wcsrchr(dir, L'\\')) sl[1] = 0;
    wchar_t p[MAX_PATH], tmp[MAX_PATH];
    swprintf_s(p, L"%sservice_record", dir);
    CreateDirectoryW(p, nullptr);
    swprintf_s(p, L"%sservice_record\\my_look_reach.txt", dir);
    swprintf_s(tmp, L"%s.tmp", p);
    wchar_t wname[17] = {}, wtag[5] = {};
    memcpy(wname, cfg + 0x20, 32);
    memcpy(wtag, cfg + 0x64, 8);
    char name[64] = {}, tag[16] = {};
    WideCharToMultiByte(CP_UTF8, 0, wname, -1, name, sizeof name, nullptr, nullptr);
    WideCharToMultiByte(CP_UTF8, 0, wtag, -1, tag, sizeof tag, nullptr, nullptr);
    FILE* f = nullptr;
    if (_wfopen_s(&f, tmp, L"wb") || !f) return;
    fprintf(f, "# made by botcore (native/reach.cpp) from the player's own configuration as they joined a Halo: Reach match"
               "\n# (their armor, colours and service tag as MCC set them); tools/service_record.py reads it\n");
    fprintf(f, "name\t%s\ntag\t%s\nconfig\t", name, tag);
    for (size_t i = 0; i < HR_CONFIG; i++) fprintf(f, "%02x", cfg[i]);
    fprintf(f, "\n");
    fclose(f);
    if (MoveFileExW(tmp, p, MOVEFILE_REPLACE_EXISTING)) {
        memcpy(last, cfg, HR_CONFIG);
        saved = true;
        logf("reach: the player's own look saved (%s)", name);
    }
}

// (custom, Nov 19) Project Noble's Armory (armory.cpp): the player wears what was bought and equipped there, not what
// MCC's own Customization has on (MCC keeps everything unlocked; only this Armory's choices are worn). Each tick the
// equipped pieces' bytes are laid over player 0's configuration in the match (game globals +0x2D8, which bots and
// later joins start from) and over the copies of it in player 0's own record, found once a match by the player's name
// and service tag (the configuration's +0x20 block: name +0x00, service tag +0x44). Untested in game: which copy the
// game builds the Spartan from at a spawn is not known, so all of them are kept; the first life may still wear MCC's
// choice. <bin>\reach_menus.ini [armory] wear=0 turns it off.
static void hr_wear_armory(uint8_t* tls, uint8_t* gg) {
    static uint8_t* seen;                             // player 0's record when its copies were found
    static int copies[4], ncopies;
    static uint32_t logged;
    uint8_t off[24], val[24];
    int n = armory_wear(off, val, 24);
    if (n <= 0 || g_playback) return;
    uint8_t* me = hr_player(tls, 0);
    if (!me || !hr_live(tls, 0)) return;
    uint8_t* cfg = gg + 0x2D8;
    bool valid = seen == me;
    for (int c = 0; valid && c < ncopies; c++)          // (still this player: its name and tag where they were)
        valid = !memcmp(me + copies[c], cfg + 0x20, 32) && !memcmp(me + copies[c] + 0x44, cfg + 0x64, 8);
    if (!valid) {
        seen = me;
        ncopies = 0;
        for (int k = 0; k + 0x80 <= (int)HR_PLAYER_SIZE && ncopies < 4; k += 2)
            if (!memcmp(me + k, cfg + 0x20, 32) && !memcmp(me + k + 0x44, cfg + 0x64, 8)) copies[ncopies++] = k;
        logged = 0;
    }
    int changed = 0;
    for (int i = 0; i < n; i++) {
        if (off[i] < 0x20 || off[i] >= HR_CONFIG) continue;
        if (cfg[off[i]] != val[i]) { cfg[off[i]] = val[i]; changed++; }
        for (int c = 0; c < ncopies; c++) {
            uint8_t* p = me + copies[c] + (off[i] - 0x20);
            if (*p != val[i]) { *p = val[i]; changed++; }
        }
    }
    if (changed && logged < 3) {                     // (a few lines a match: what was found and laid)
        logged++;
        logf("armory: %d byte(s) laid over the player's configuration; %d copies in the player's record (+0x%X +0x%X)",
             changed, ncopies, ncopies > 0 ? copies[0] : 0, ncopies > 1 ? copies[1] : 0);
    }
}

static int64_t hr_add_bot(uint8_t* tls, int arg) {
    uint8_t* globals = *(uint8_t**)(tls + 0x48);
    uint8_t* me = hr_player(tls, 0);
    int slot = hr_free_slot();
    if (!globals || !me || slot < 0) return -2;
    __try { hr_save_my_look(globals + 0x2D8); }       // (the player's own look, for the Service Record)
    __except (EXCEPTION_EXECUTE_HANDLER) {}
    int index = -1;
    for (int i = 1; i < HB_MAX_PLAYERS; i++) if (hr_player(tls, i) && !hr_live(tls, i)) { index = i; break; }
    if (index < 0) return -3;
    uint8_t cfg[HR_CONFIG];
    memcpy(cfg, globals + 0x2D8, HR_CONFIG);         // player 0's configuration as it joined
    cfg[0] = 1;
    // the machine: a player on the host's machine (arg bit 17) becomes a local user and H3
    // splits the screen for it; a machine-less one (bit 16) shows as gone and its team loses
    // (both verified). Default: an unknown machine identifier, so the machine index is -1 and
    // FUN_1800e2928 maps no local user, but the player is not flagged machine-less.
    cfg[1] = (arg & (1 << 16)) ? 1 : 0;
    if (!(arg & ((1 << 16) | (1 << 17)))) {
        *(uint32_t*)(cfg + 0x10) = 0xB07B0000u | (uint32_t)index;
        *(uint16_t*)(cfg + 0x14) = 0xB07B;
    }
    cfg[8] = 0xFF;                                    // no controller
    *(int32_t*)(cfg + 0xC) = -1;                      // no user
    *(uint64_t*)(cfg + 0x16) = 0xB07B07B000000000ull | (uint64_t)index;   // a player identifier (unaligned)
    int team = (arg >> 8) & 0xFF;                     // 0xFF = keep player 0's
    // team: int at configuration +0x98 (config +0xB0, player +0xF0; FUN_1800e2370). Player 0's
    // team on a bot leaves one team in free for all and the match ends at once (as in H2)
    if (team != 0xFF) cfg[0x98] = (uint8_t)team;     // Reach: team byte (FUN_1800440a4)
    wchar_t name[16] = {};
    if (g_shm->cmd_name[0]) { wcsncpy_s(name, 16, g_shm->cmd_name, 15); g_shm->cmd_name[0] = 0; }
    else swprintf_s(name, 16, L"Bot %d", slot + 1);
    memcpy(cfg + 0x20, name, 32);
    // the rest of the identity was the player's (logs/reach_names.txt: every bot showed the host's name and service
    // tag on the scoreboard and the post-game screen): the second name +0x78, the service tag +0x64 (4 characters)
    // and the Xbox user id +0x40 (the same made-up id as +0x16)
    memcpy(cfg + 0x78, name, 32);
    wchar_t tag[4] = {};
    bot_service_tag(name, tag);
    memcpy(cfg + 0x64, tag, 8);
    *(uint64_t*)(cfg + 0x40) = 0xB07B07B000000000ull | (uint64_t)index;
    if (g_shm->cmd_look_game == (4u | HB_LOOK_ROLL)) {   // its own armor: random picks from the game's Armory
        uint32_t seed = 0;
        uint16_t slots = 0, none = 0;
        memcpy(&seed, g_shm->cmd_look, 4);
        memcpy(&slots, g_shm->cmd_look + 4, 2);
        memcpy(&none, g_shm->cmd_look + 6, 2);          // v10: slots set to the game's none (armor effects off)
        g_shm->cmd_look_game = 0;
        __try { hr_roll_armor(cfg, seed, slots, none); }
        __except (EXCEPTION_EXECUTE_HANDLER) { logf("reach armor roll faulted (seed %08x slots %04x none %04x)", seed, slots, none); }
        int n = g_shm->cmd_look[9];                      // then n (u16 offset, u8 value) over the configuration
        for (int k = 0; k < n && 12 + 3 * k < 64; ++k) {  // (colours: primary +0x49, secondary +0x4A)
            uint16_t off = 0;
            memcpy(&off, g_shm->cmd_look + 10 + 3 * k, 2);
            if (off < HR_CONFIG) cfg[off] = g_shm->cmd_look[12 + 3 * k];
        }
    } else {
        hb_apply_look(g_shm, 4, cfg, HR_CONFIG);     // its own armor and colours (brain/looks.py)
    }
    // what MCC shows for it (name, tags, emblem: report.cpp), before MCC first looks the new player up
    report_note_bot(index, name, tag, cfg[0x98], g_shm->cmd_clan, g_shm->cmd_emblem);
    int h = ((hr_new_at_fn)(g_hr + HR_PLAYER_NEW_AT))(index, cfg, 0);
    if (h != -1) {
        // flags bit 0: what the session sets for a joined player (H2's "present" bit); a player of
        // an unknown machine never gets it and never spawns. Set, the engine spawns the bot and
        // clears the bits (verified on Construct)
        *(uint32_t*)(hr_player(tls, index) + 4) |= 1;
        // the host's machine identifier (player +0x14, 6 bytes), set after creation (at creation
        // it maps a local user and splits the screen): the server applies damage of a player's
        // shots only when his own machine is this one, else it waits for that machine's hit
        // report, which a bot never sends (verified on Reach: bot DMR hits did 0 damage, then 0.25 each)
        memcpy(hr_player(tls, index) + 0x14, hr_player(tls, 0) + 0x14, 6);
        g_shm->actions[slot].seq = 0;
        g_shm->bot_player_index[slot] = index;
        hr_net_add(tls, index, slot, cfg);                // (netbots=: the joined machines' player add)
        __try { hr_mb_add(tls, index, slot, cfg); }       // (netbots=3: a session member)
        __except (EXCEPTION_EXECUTE_HANDLER) { logf("netmembers: index %d faulted", index); }
    }
    logf("reach add_bot index %d team %d -> %08x", index, team, h);
    return (int64_t)h;
}

// Invasion: co-op (fireteam) spawning. Megalo action 0x5A (per player, FUN_1800f2dac; per team FUN_1801f2c4c)
// writes a byte at game globals (TLS +0x20) +0x38C + player * 0xF0; multiplayer engines 1 and 2 return it from
// vtable +0x118 (FUN_180149874, via FUN_1800810ac), and the spawn check (FUN_1800ffabc, ghidra/hr_spawnchk.c) then
// waits for the player's spawn choice (a teammate to spawn on, or a base spot) from the spawn screen. A bot has no
// spawn screen and never respawned. Called from the spawn-check hook (spawnhook.cpp) just before the check, for
// bots only: the byte cleared, a bot respawns on the normal timer at the phase's spawn points (the base spots a
// person may pick too). ghidra/hr_spawn_choice.c, hr_coop_spawn.c. (s139 kept the byte and made the choice for the
// bot, +0x1D8 = 0: 136 of 303 spawns still waited the 6 s it gave before clearing the byte 211159. Now where a bot
// spawns is the brain's pick, hr_spawn_moves.)
void hr_bot_solo_spawn(uint32_t player) {
    int index = player & 0xFFFF;
    if (!g_shm || index >= HB_MAX_PLAYERS) return;
    bool bot = false;
    for (int i = 0; i < HB_MAX_PLAYERS; i++) bot |= g_shm->bot_player_index[i] == index;
    if (!bot) return;
    __try {
        uint8_t* tls = hr_tls();
        uint8_t* gg = tls ? *(uint8_t**)(tls + 0x20) : nullptr;
        if (gg) gg[0x38C + (size_t)index * 0xF0] = 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
}

// Firefight respawns (GitHub #12: a bot that died stayed dead). The players update's per-player respawn handler
// FUN_18004633c (ghidra/hr_respawn_tick.c) counts a dead player's respawn time (+0x1B4, +0x1B8 = 1 pending), then
// spawns him with FUN_18004a9c8 and, in a game whose teams have lives (Firefight: game globals +0x16C + team * 4, the
// team at player +0xAC, -1 = no limit; ghidra/hr_team_lives.c), takes one of his team's lives (FUN_18010e184); none
// left, none spawn. Its why-not byte +0x408: 1 waiting, 13 the spawn failed.
// Where a Firefight bot respawns. Firefight spawns everyone as co-op (FUN_1800810ac true): a dead player comes back at
// the location stored in his player (+0x3EC position, +0x3F8 forward, +0x410 set; FUN_180049ce8,
// ghidra/hr_spawn_where.c), which the person's death screen fills (its zone, "Pavilion"). Nothing fills a bot's, so
// its spawn failed every time (live s186: why 13, no spawn point, a good biped). Before the respawn handler: a dead
// bot of a team with lives (Firefight) gets the person's own last spawn point, or else a spot 1.5 u behind him;
// the game then spawns it on time and takes the life from the team as for him (live s187 Beachhead: bots back
// after 10.0 s like the person, the team's lives 6 -> 0 one per respawn, then they waited)
void hr_bot_spawn_point(uint32_t player) {
    static bool logged[HB_MAX_PLAYERS];
    int index = player & 0xFFFF;
    if (!g_shm || !g_hr || index >= HB_MAX_PLAYERS) return;
    bool bot = false;
    for (int i = 0; i < HB_MAX_PLAYERS; i++) bot |= g_shm->bot_player_index[i] == index;
    if (!bot) return;
    __try {
        uint8_t* tls = hr_tls();
        uint8_t* p = tls ? hr_player(tls, index) : nullptr;
        uint8_t* gg = tls ? *(uint8_t**)(tls + 0x20) : nullptr;
        if (!p || !gg) return;
        if (*(int32_t*)(p + 0x28) != -1) { logged[index] = false; return; }
        int team = (int8_t)p[0xAC];
        if (team < 0 || team >= 8 || *(int32_t*)(gg + 0x16C + team * 4) < 0 || p[0x410]) return;   // (no lives: not Firefight)
        uint8_t* me = nullptr;                      // the person: the first player no bot is
        for (int i = 0; i < HB_MAX_PLAYERS && !me; i++) {
            bool b = false;
            for (int k = 0; k < HB_MAX_PLAYERS; k++) b |= g_shm->bot_player_index[k] == i;
            if (!b && hr_live(tls, i)) me = hr_player(tls, i);
        }
        if (!me) return;
        float* at = (float*)(p + 0x3EC);
        const float* his = (const float*)(me + 0x3EC);
        const char* from;
        if (his[0] || his[1] || his[2]) {           // his last spawn point and facing (the game's own pick)
            memcpy(p + 0x3EC, me + 0x3EC, 24);
            from = "his last spawn point";
        } else {
            uint8_t* u = hr_object(tls, *(uint32_t*)(me + 0x28));
            if (!u) return;                         // (he is down too, and never spawned at a point: wait)
            const float* pos = (const float*)(u + 0x44);
            const float* fwd = (const float*)(u + 0x50);
            at[0] = pos[0] - 1.5f * fwd[0]; at[1] = pos[1] - 1.5f * fwd[1]; at[2] = pos[2] + 0.1f;
            at[3] = fwd[0]; at[4] = fwd[1]; at[5] = 0.0f;
            from = "behind him";
        }
        p[0x410] = 1;
        if (!logged[index]) {
            logged[index] = true;
            logf("reach respawn: bot %d spawns at %s (%.1f %.1f %.1f)", index, from, at[0], at[1], at[2]);
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
}

// Invasion spawns by the player's rules ("if tier 1 > Spawn river unlocked, Spawn Spire locked, if tier 2 > Spawn spire
// unlocked, Elites prefer spire spawn, Spartans prefer River and surrounding area spawn and ally"): while a bot is dead
// the brain picks one of the spawns a person is offered (brain/invasion.py honor_spawn: a named spawn of its side and
// phase, or behind a teammate) into spawn_at; the bot spawns on time (hr_bot_solo_spawn) and its new unit is moved
// there on its first tick by object_teleport's inner call, FUN_1801ec468(object, position, forward, up, 1)
// (ghidra/hr_teleport_inner.c: out of any vehicle, the player's own teleport FUN_180049278, then the facing): what
// Reach's scripts do to a player. Its first bytes are checked (cmp ecx, -1; je) before every call. Each move goes in
// the match's film (film.cpp R_SPAWN), so Theater moves the bot at the same tick
static const uintptr_t HR_TELEPORT = 0x1EC468;
static const uint8_t HR_TELEPORT_HEAD[9] = {0x83, 0xF9, 0xFF, 0x0F, 0x84, 0x0E, 0x02, 0x00, 0x00};
typedef void(__fastcall* hr_teleport_fn)(uint32_t object, const float* pos, const float* fwd, const float* up, char flag);

static void hr_spawn_moves(uint8_t* tls, const film_frame* fr, uint32_t tick) {
    static uint32_t last_unit[HB_MAX_PLAYERS] = {~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u, ~0u};
    static bool head_logged = false;
    for (int i = 0; i < HB_MAX_PLAYERS; i++) {
        int index = fr->index[i];
        if (index < 0 || index >= HB_MAX_PLAYERS || !hr_live(tls, index)) continue;
        uint32_t unit = *(uint32_t*)(hr_player(tls, index) + 0x28);
        if (!hb_spawn_take(unit, &last_unit[index], g_shm->spawn_seq[index], &g_shm->spawn_done[index])) continue;
        const float* at = g_shm->spawn_at[index];
        if (!isfinite(at[0]) || !isfinite(at[1]) || !isfinite(at[2]) || !isfinite(at[3])) continue;   // called off (NaN)
        if (memcmp(g_hr + HR_TELEPORT, HR_TELEPORT_HEAD, sizeof HR_TELEPORT_HEAD)) {
            if (!head_logged) logf("reach spawn: the teleport's first bytes differ (another game build): bots spawn where the game puts them");
            head_logged = true;
            return;
        }
        float pos[3] = {at[0], at[1], at[2]}, fwd[3] = {cosf(at[3]), sinf(at[3]), 0.0f}, up[3] = {0.0f, 0.0f, 1.0f};
        ((hr_teleport_fn)(g_hr + HR_TELEPORT))(unit, pos, fwd, up, 1);
        film_spawn(tick, index, at);
        logf("reach spawn: bot %d moved to (%.2f, %.2f, %.2f)", index, pos[0], pos[1], pos[2]);
    }
}

// a bot's loadout from its next spawn: what the host's player_loadout_request handler does
// (FUN_180458238, ghidra/hr_loadout_perform.c): player +0x3E4 and +0x3E8 = the slot. Bots only.
static int64_t hr_set_loadout(uint8_t* tls, int index, int slot) {
    bool bot = false;
    for (int i = 0; i < HB_MAX_PLAYERS; i++) bot |= g_shm->bot_player_index[i] == index;
    if (!bot || !hr_live(tls, index)) return -1;
    uint8_t* p = hr_player(tls, index);
    *(int32_t*)(p + 0x3E4) = slot;
    *(int32_t*)(p + 0x3E8) = slot;
    return slot;
}

static void hr_run_command(uint8_t* tls) {
    // only commands marked for Halo 3 (cmd_arg bit 26), like H2's bit 24 / H3's 25
    if (g_shm->cmd_seq == g_shm->cmd_done_seq || !(g_shm->cmd_arg & (1 << 26))) return;
    g_shm->cmd_fault = 0;
    __try {
        if (g_shm->cmd == HB_CMD_ADD_BOT) g_shm->cmd_result = hr_add_bot(tls, g_shm->cmd_arg);
        else if (g_shm->cmd == HB_CMD_SET_LOADOUT)
            g_shm->cmd_result = hr_set_loadout(tls, g_shm->cmd_arg & 0xFF, (g_shm->cmd_arg >> 8) & 7);
        else g_shm->cmd_result = -1;
    } __except (EXCEPTION_EXECUTE_HANDLER) { g_shm->cmd_fault = 1; g_shm->cmd_result = -1; }
    g_shm->cmd_done_seq = g_shm->cmd_seq;
}


// (custom, Nov 11) network watch, read only: a snapshot in the log of this machine's player table and of every biped
// with what points at it, for comparing the host's view of a custom game with a joined friend's. The friend saw the
// bots slide without animations and his own team as enemies: bots are made with player_new_at on the host only (not
// through the session), so the client may have no player behind their bodies. Per live player: index, salt, flags
// (+4), machine (+0x14, 6 bytes), team (+0xAC), unit (+0x28), name (+0xB0). Per biped (object entry type 0): its
// handle, position, the player whose +0x28 names it, and the offsets in its first 0x600 bytes holding a live
// player's handle (salt << 16 | index; the unit's own player link is not mapped in Reach yet). Every 10 s, and at most
// once a second when the live players or bipeds change. "netwatch first tick" says the hook runs on this machine
static void hr_net_dump(uint8_t* tls, uint8_t* gg, uint32_t live, uint32_t bipeds, const uint32_t* handle,
                        uint8_t* ents, int omax) {
    __try {
        logf("netwatch tick %u playback %d live %04x bipeds %u", gg ? *(uint32_t*)(gg + HR_GG_TICKS) : 0,
             gg ? (int)gg[HR_GG_PLAYBACK] : -1, live, bipeds);
        for (int i = 0; i < HB_MAX_PLAYERS; i++) {
            if (!(live >> i & 1)) continue;
            uint8_t* p = hr_player(tls, i);
            const uint8_t* m = p + 0x14;
            wchar_t name[17] = {};
            memcpy(name, p + 0xB0, 32);
            int bot = -1;
            for (int s = 0; s < HB_MAX_PLAYERS; s++) if (g_shm->bot_player_index[s] == i) bot = s;
            // (Nov 12) also its identifier (+8), machine slot (+0x1A), controller (+0x1C) and user (+0x20): FUN_18004482c
            logf("netwatch  player %2d handle %08x flags %08x machine %02x%02x%02x%02x%02x%02x slot %d ctl %d user %d "
                 "id %016llx team %d unit %08x bot %d %ls",
                 i, handle[i], *(uint32_t*)(p + 4), m[0], m[1], m[2], m[3], m[4], m[5], (int)*(int16_t*)(p + 0x1A),
                 *(int32_t*)(p + 0x1C), *(int32_t*)(p + 0x20), (unsigned long long)*(uint64_t*)(p + 8),
                 (int)(int8_t)p[0xAC], *(uint32_t*)(p + 0x28), bot, name);
        }
        for (int i = 0; ents && i < omax; i++) {
            uint8_t* e = ents + (size_t)i * 0x18;
            uint8_t* o = *(uint8_t**)(e + 0x10);
            if (!*(uint16_t*)e || e[4] != 0 || !o) continue;
            uint32_t h = (uint32_t)*(uint16_t*)e << 16 | (uint32_t)i;
            int owner = -1;
            for (int k = 0; k < HB_MAX_PLAYERS; k++)
                if ((live >> k & 1) && *(uint32_t*)(hr_player(tls, k) + 0x28) == h) owner = k;
            char refs[160] = {};
            size_t n = 0;                                  // (one entry is at most 9 characters)
            for (size_t off = 0; off + 4 <= 0x600 && n < sizeof refs - 16; off += 4) {
                uint32_t v = *(uint32_t*)(o + off);
                for (int k = 0; k < HB_MAX_PLAYERS && n < sizeof refs - 16; k++)
                    if ((live >> k & 1) && v == handle[k])
                        n += (size_t)sprintf_s(refs + n, sizeof refs - n, " +%03zx=p%d", off, k);
            }
            const float* pos = (const float*)(o + 0x44);
            logf("netwatch  biped %08x at %.1f %.1f %.1f owner %d refs%s", h, pos[0], pos[1], pos[2], owner,
                 n ? refs : " none");
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) { logf("netwatch faulted"); }
}

static void hr_net_watch(uint8_t* tls, uint8_t* gg) {
    static ULONGLONG last = 0;
    static uint32_t last_live = 0, last_bipeds = 0;
    static bool first = true;
    __try {
        if (first) { first = false; logf("netwatch first tick (players update runs on this machine)"); }
        uint8_t* ohdr = *(uint8_t**)(tls + 0x10);
        uint8_t* ents = ohdr ? *(uint8_t**)(ohdr + 0x50) : nullptr;
        int omax = ohdr ? *(int32_t*)(ohdr + 0x2C) : 0;
        uint32_t live = 0, bipeds = 0, handle[HB_MAX_PLAYERS] = {};
        for (int i = 0; i < HB_MAX_PLAYERS; i++)
            if (hr_live(tls, i)) { live |= 1u << i; handle[i] = (uint32_t)*(uint16_t*)hr_player(tls, i) << 16 | (uint32_t)i; }
        for (int i = 0; ents && i < omax; i++) {
            uint8_t* e = ents + (size_t)i * 0x18;
            if (*(uint16_t*)e && e[4] == 0 && *(uint8_t**)(e + 0x10)) bipeds++;
        }
        ULONGLONG now = GetTickCount64();
        bool changed = live != last_live || bipeds != last_bipeds;
        if (!(now - last >= 10000 || (changed && now - last >= 1000))) return;
        last = now; last_live = live; last_bipeds = bipeds;
        // logf also sets the panel's status line: kept as it was (the snapshot is for the log only)
        char status[sizeof g_shm->status];
        memcpy(status, g_shm->status, sizeof status);
        hr_net_dump(tls, gg, live, bipeds, handle, ents, omax);
        memcpy(g_shm->status, status, sizeof status);
    } __except (EXCEPTION_EXECUTE_HANDLER) { logf("netwatch faulted"); }
}

// (custom, Nov 27) film check, for the owner's films that drop to MCC's menu ("film isn't available") a second or two
// after the Spartans spawn (botcore_pg64.log: every bot film tonight; at the spawn all 16 bodies were where the match
// had them). Each match and each viewing of a film writes, for its first FC_TICKS ticks, one line a tick: every live
// player's unit, its position (the float bits) and a hash of the action it is given this tick, as the game gets them
// (just before the players update). tools/film_check.py lines a film's file up with its match's and names the first
// tick and player that differ. Files: <films folder>\check\<film key> match|film <time>.txt, the newest FC_KEEP kept.
static FILE* g_fc;
static uint64_t g_fc_key;
static uint32_t g_fc_last, g_fc_ticks;
static int g_fc_playback = -1;
static const uint32_t FC_TICKS = 5400;
static const int FC_KEEP = 16;

void film_dir(wchar_t* out);                    // botcore.cpp: %LOCALAPPDATA%\ProjectProvingGrounds\films

static void hr_fc_prune(const wchar_t* dir) {   // the newest FC_KEEP stay
    wchar_t pat[MAX_PATH];
    swprintf_s(pat, L"%s\\*.txt", dir);
    struct ent { FILETIME t; wchar_t name[96]; };
    static ent all[128];
    int n = 0;
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do { if (n < 128) { all[n].t = fd.ftLastWriteTime; wcsncpy_s(all[n].name, fd.cFileName, _TRUNCATE); n++; } }
    while (FindNextFileW(h, &fd));
    FindClose(h);
    for (int i = 0; i < n; i++) {
        int newer = 0;
        for (int j = 0; j < n; j++) if (CompareFileTime(&all[j].t, &all[i].t) > 0) newer++;
        if (newer >= FC_KEEP) { wchar_t p[MAX_PATH]; swprintf_s(p, L"%s\\%s", dir, all[i].name); DeleteFileW(p); }
    }
}

static uint32_t hr_fc_hash(const uint8_t* p, size_t n) {   // FNV-1a
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; i++) { h ^= p[i]; h *= 16777619u; }
    return h;
}

static void hr_film_check(uint8_t* tls, uint8_t* gg, const uint8_t* actions) {
    __try {
        uint64_t key = film_hash(gg, HR_GG_OPTIONS);
        uint32_t tick = *(uint32_t*)(gg + HR_GG_TICKS);
        int pb = gg[HR_GG_PLAYBACK] != 0;
        if (key != g_fc_key || pb != g_fc_playback || tick < g_fc_last) {
            bool start = tick < 30;                  // a match's or a viewing's start; later = a rewind or a skip
            if (g_fc) {
                fclose(g_fc); g_fc = nullptr;
                if (!start) logf("filmcheck: the film went back to tick %u: this viewing's check ends there", tick);
            }
            g_fc_key = key; g_fc_playback = pb; g_fc_ticks = 0;
            if (start) {
                wchar_t dir[MAX_PATH], p[MAX_PATH];
                film_dir(dir);
                wcscat_s(dir, L"\\check");
                CreateDirectoryW(dir, nullptr);
                hr_fc_prune(dir);
                SYSTEMTIME st; GetLocalTime(&st);
                swprintf_s(p, L"%s\\%016llx %s %04u%02u%02u-%02u%02u%02u.txt", dir, (unsigned long long)key,
                           pb ? L"film" : L"match", st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond);
                if (_wfopen_s(&g_fc, p, L"w") != 0) g_fc = nullptr;
                if (g_fc) {
                    fprintf(g_fc, "filmcheck 1 key %016llx %s netbots %u\n", (unsigned long long)key, pb ? "film" : "match", g_netbots);
                    logf("filmcheck: writing %ls", p);
                }
            }
        }
        g_fc_last = tick;
        if (!g_fc) return;
        if (g_fc_ticks++ >= FC_TICKS) { fclose(g_fc); g_fc = nullptr; logf("filmcheck: %u ticks written", FC_TICKS); return; }
        uint32_t mask = *(const uint32_t*)(actions + 8);
        fprintf(g_fc, "%u %04x", tick, mask & 0xFFFF);
        for (int i = 0; i < HB_MAX_PLAYERS; i++) {
            if (!hr_live(tls, i)) continue;
            uint32_t uh = *(uint32_t*)(hr_player(tls, i) + 0x28);
            uint8_t* u = uh != 0xFFFFFFFFu ? hr_object(tls, uh) : nullptr;
            uint32_t pos[3] = {};
            if (u) memcpy(pos, u + 0x44, sizeof pos);
            uint32_t ah = mask >> i & 1 ? hr_fc_hash(actions + 0x10 + (size_t)i * HR_ACTION, HR_ACTION) : 0;
            fprintf(g_fc, " %d:%08x:%08x,%08x,%08x:%08x", i, uh, pos[0], pos[1], pos[2], ah);
        }
        fputc('\n', g_fc);
        if (g_fc_ticks % 30 == 0) fflush(g_fc);          // (read while MCC still runs)
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        if (g_fc) { fclose(g_fc); g_fc = nullptr; }
        logf("filmcheck faulted: off for this match");
    }
}

// (custom, Dec 5) each bot slot's view carried along the man it tracks between brain passes (shared.h hb_carry_tick)
static hb_carry g_hr_carry[HB_MAX_PLAYERS];
static uint32_t g_hr_carry_tick;

// (Dec 5, 2b) every player's place by botcore's tick (shared.h game_tick, the count the brain reads with the game): the
// last 64 ticks (about 1 s), his vehicle's place when he rides; stamped with the tick whose state it is (the hook runs
// before the tick's update: the place now is the last tick's)
static float g_hr_hist[HB_MAX_PLAYERS][64][3];
static uint32_t g_hr_hist_tick[HB_MAX_PLAYERS][64];

static uint8_t* hr_root(uint8_t* tls, int index) {
    uint32_t h = *(uint32_t*)(hr_player(tls, index) + 0x28);
    uint8_t* u = h != 0xFFFFFFFFu ? hr_object(tls, h) : nullptr;
    if (u && *(uint32_t*)(u + 0x14) != 0xFFFFFFFFu) u = hr_object(tls, *(uint32_t*)(u + 0x14));
    return u;
}

static void hr_hist_record(uint8_t* tls, uint32_t tick) {
    for (int i = 0; i < HB_MAX_PLAYERS; i++) {
        __try {
            uint8_t* r = hr_live(tls, i) ? hr_root(tls, i) : nullptr;
            if (!r) continue;
            memcpy(g_hr_hist[i][tick & 63], r + 0x44, 12);
            g_hr_hist_tick[i][tick & 63] = tick;
        } __except (EXCEPTION_EXECUTE_HANDLER) {}
    }
}

static const float* hr_hist_at(int index, uint32_t tick) {
    if (index < 0 || index >= HB_MAX_PLAYERS) return nullptr;
    return g_hr_hist_tick[index][tick & 63] == tick ? g_hr_hist[index][tick & 63] : nullptr;
}

// a bot's view this tick: its action's, carried along the man its brain named for it (shared.h aim_track) while it is on
// foot and he lives, from the ticks its aim was worked out for (2b); his place is his vehicle's when he rides (a seated
// unit's own place is its seat's). index: the bot's player index; now: botcore's tick whose state this is
static void hr_carry_view(uint8_t* tls, int slot, int index, uint32_t unit_h, uint8_t* unit, const hb_action& a,
                          uint32_t track, uint32_t tick, uint32_t now, float* yaw, float* pitch) {
    int tgt = hb_track_target(track);
    bool ok = unit && tgt >= 0 && tgt < HB_MAX_PLAYERS && hb_track_seq_ok(track, a.seq)
              && *(uint32_t*)(unit + 0x14) == 0xFFFFFFFFu && hr_live(tls, tgt);
    uint32_t th = ok ? *(uint32_t*)(hr_player(tls, tgt) + 0x28) : 0xFFFFFFFFu;
    uint8_t* root = ok ? hr_root(tls, tgt) : nullptr;
    ok = ok && root;
    static const float zero[3] = {0, 0, 0};
    const float* sp = unit ? (const float*)(unit + 0x44) : zero;
    const float* tp = ok ? (const float*)(root + 0x44) : zero;
    const float *s_ref = nullptr, *t_ref = nullptr;
    if (ok && hb_track_lead_s(track) != 15) {
        uint32_t read = hb_track_tick(now, hb_track_read(track));
        uint32_t rt = read + hb_track_lead_t(track), rs = read + hb_track_lead_s(track);
        if (now >= rt && now - rt <= HB_CATCHUP_TICKS) t_ref = hr_hist_at(tgt, rt);
        if (now >= rs && now - rs <= HB_CATCHUP_TICKS) s_ref = hr_hist_at(index, rs);
    }
    hb_carry_tick(&g_hr_carry[slot], a.seq, ok ? 1 : 0, tick, unit_h, sp, th, tp, a.yaw, a.pitch, yaw, pitch, s_ref,
                  t_ref);
}

static void __fastcall h_hr_update(uint8_t* actions) {
    if (g_shm) {
        g_shm->game_tick++;
        g_hr_tick_ms = GetTickCount64();             // (netbots=3: a match is ticking)
        __try {
            uint8_t* tls = hr_tls();
            uint8_t* gg = tls ? *(uint8_t**)(tls + 0x48) : nullptr;
            const film_frame* fr = nullptr;
            if (gg) {
                g_playback = gg[HR_GG_PLAYBACK] != 0;
                fr = film_tick(film_hash(gg, HR_GG_OPTIONS), *(uint32_t*)(gg + HR_GG_TICKS), g_playback != 0, 1u << 26);
            }
            g_shm->game = 4;
            if (tls && gg) {                             // (custom, Nov 19: the Armory's pieces on the player)
                __try { hr_wear_armory(tls, gg); }
                __except (EXCEPTION_EXECUTE_HANDLER) {}
            }
            if (tls) hr_net_watch(tls, gg);
            if (tls && g_netbots) hr_net_pump(gg);
            if (tls && fr) {
                hr_run_command(tls);
                while (film_more(*(uint32_t*)(gg + HR_GG_TICKS))) hr_run_command(tls);   // a film: this tick's others
                hr_spawn_moves(tls, fr, *(uint32_t*)(gg + HR_GG_TICKS));
                // (upstream 0.3.0, build 20261115-0215) first person passenger: off, or a film, nothing patched
                __try { hr_passenger_fp(tls, *(uint32_t*)(gg + HR_GG_TICKS), g_playback != 0); } __except (EXCEPTION_EXECUTE_HANDLER) {}
                // (upstream 0.3.0, build 20261116-2330) third person, this tick: off, or no hooks, it does nothing
                __try { hr_reticle_tick(*(uint32_t*)(gg + HR_GG_TICKS)); if (!g_playback) hr_tp_apply(tls, actions); else hr_tp_film(); } __except (EXCEPTION_EXECUTE_HANDLER) {}
                if (*(uint32_t*)(actions + 8) & 1) {        // player 0's action, for decoding
                    memcpy(g_shm->dbg_action, actions + 0x10, HR_ACTION);
                    g_shm->dbg_seq++;
                }
                {   // (a film rewound, or a new match: the carries start again)
                    uint32_t t = *(uint32_t*)(gg + HR_GG_TICKS);
                    if (t < g_hr_carry_tick) memset(g_hr_carry, 0, sizeof g_hr_carry);
                    g_hr_carry_tick = t;
                    hr_hist_record(tls, g_shm->game_tick - 1);   // (2b: the places the brain may have read)
                }
                for (int i = 0; i < HB_MAX_PLAYERS; i++) {
                    int index = fr->index[i];               // this tick's input, frozen (film.cpp: a film replays it)
                    // flags bit 0 every tick: the players update spawns (and respawns) a player
                    // without a unit only while it is set (FUN_1800e444c's spawn loop), and the
                    // session clears it for a player of no known machine between ticks
                    if (index >= 0 && hr_live(tls, index)) *(uint32_t*)(hr_player(tls, index) + 4) |= 1;
                    const hb_action& a = fr->act[i];
                    if (index < 0 || !a.seq || !hr_live(tls, index)) continue;
                    uint8_t* act = actions + 0x10 + (size_t)index * HR_ACTION;
                    *(uint32_t*)(actions + 8) |= 1u << index;
                    if (g_shm->h2_raw_valid == 2) { memcpy(act, g_shm->h2_raw_action, HR_ACTION); continue; }   // decoding
                    if (*(uint32_t*)(actions + 8) & 1) memcpy(act, actions + 0x10, HR_ACTION);
                    // decoded live (tools/h2_action_record.py): +0x08 control flags (jump 0x2, fire
                    // 0x40000000), +0x10 yaw, +0x14 pitch, +0x1C throttle forward, +0x20 throttle
                    // left, +0x38 trigger, +0x40 action flags (E held 0x100000), +0x44 weapon set /
                    // +0x46 primary / +0x47 secondary index, +0xA0 input history (template)
                    uint8_t* unit = hr_object(tls, *(uint32_t*)(hr_player(tls, index) + 0x28));
                    // unit +0x34C = the action's +0x44..+0x47 (weapon set, wanted primary / secondary index):
                    // the unit takes +0x46 only when +0x44 matches its +0x34C (FUN_180483468), and the game's
                    // own input copies +0x34C there (FUN_18004bc0c). +0x348 (s65 and before) never matched:
                    // 338 switch requests in the player's Reach games, no switch. The game drops an action
                    // whose primary equals its secondary (FUN_180046ac8)
                    if (unit) memcpy(act + 0x44, unit + 0x34C, 4);
                    // +0x54: three interaction slots (u16 type, object at +8; type 0 = none), the player's
                    // in the template: his pickup prompt, his melee target (type 0xE, the melee's fallback
                    // target in FUN_18004bc0c). A bot has none of its own
                    for (int k = 0; k < 3; k++) {
                        memset(act + 0x54 + 12 * k, 0, 12);
                        *(int32_t*)(act + 0x54 + 12 * k + 8) = -1;
                    }
                    // +0x7C: the aim assist block (weights +0x8C / +0x90; FUN_18010e8f8). the player's passed the
                    // action check whole, but pulled the bot's shots toward his target: no weights, no assist
                    // (custom, Nov 21) and no target: the player's own +0x78 / +0x80 / +0x88 (the man under his red
                    // reticle) were still copied in, so a bot he aimed at had itself as its target. Its rounds went
                    // into the ground at its feet (the owner's theater screenshots, Sword117 at 71.6 / 72.1 s on
                    // Asylum) and Noble rounds at him hit 27-36% with his reticle on the shooter, 47-55% without
                    // (logs/trace_reach_forge_halo_20261121-135535 / -150927). The block as his action carries it
                    // with nobody under the reticle (5659 of 5659 ticks, logs/reload_capture_20261120-234526):
                    // +0x78 0, +0x7C / +0x80 / +0x84 0xFFFFFFFF, +0x88..+0x9F 0. A bot's own target is set below
                    *(uint32_t*)(act + 0x78) = 0;
                    memset(act + 0x7C, 0xFF, 12);
                    memset(act + 0x88, 0, 0x18);
                    // the red reticle's target (shared.h hb_target), as the player's own action carries it (live,
                    // Boardwalk Infection, logs/tmp/aa_watch.py, his reticle red on a zombie): +0x78 1, +0x7C node,
                    // +0x80 the man's unit, +0x88 weight 1.0, +0x8C 0, +0x9C flags 4; within melee reach his input
                    // also puts the man in interaction slot 1 as the melee target (+0x60 type 0xE, +0x68 the unit).
                    // Cleared for bots before: no sword press lunged (issue #3)
                    int tgt = hb_target(a.buttons);
                    if (tgt >= 0 && tgt < HB_MAX_PLAYERS && hr_live(tls, tgt)) {
                        uint32_t th = *(uint32_t*)(hr_player(tls, tgt) + 0x28);
                        if (th != 0xFFFFFFFFu && hr_object(tls, th)) {
                            *(uint32_t*)(act + 0x78) = 1;
                            *(uint32_t*)(act + 0x7C) = 0;
                            *(uint32_t*)(act + 0x80) = th;
                            *(float*)(act + 0x88) = 1.0f;
                            memset(act + 0x8C, 0, 0x10);
                            *(uint32_t*)(act + 0x9C) = 4;
                            *(uint16_t*)(act + 0x60) = 0xE;
                            *(uint32_t*)(act + 0x68) = th;
                        }
                    }
                    // applied only when the int at +0 is 1 and +4 equals the unit's life counter
                    // (unit +0x288; FUN_180047050), as in Halo 3: player 0's template carries his
                    *(int32_t*)act = 1;
                    if (unit) act[4] = unit[0x288];
                    int want = (int)((a.buttons >> HB_WEAPON_SHIFT) & 7) - 1;
                    if (want >= 0) { act[0x46] = (uint8_t)want; if (act[0x47] == act[0x46]) act[0x47] = 0xFF; }
                    uint32_t b = a.buttons, flags = 0;
                    if (b & HB_BTN_JUMP) flags |= 0x2;
                    if (b & HB_BTN_FIRE) flags |= 0x40000000;
                    *(uint32_t*)(act + 0x08) = flags;
                    *(uint32_t*)(act + 0x0C) = 0;
                    float vy = a.yaw, vp = a.pitch;
                    __try {
                        hr_carry_view(tls, i, index, *(uint32_t*)(hr_player(tls, index) + 0x28), unit, a, fr->track[i],
                                      *(uint32_t*)(gg + HR_GG_TICKS), g_shm->game_tick - 1, &vy, &vp);
                    }
                    __except (EXCEPTION_EXECUTE_HANDLER) { vy = a.yaw; vp = a.pitch; }
                    *(float*)(act + 0x10) = vy;
                    *(float*)(act + 0x14) = vp;
                    *(float*)(act + 0x18) = 0.0f;
                    *(float*)(act + 0x1C) = a.forward;
                    *(float*)(act + 0x20) = a.strafe;
                    *(float*)(act + 0x38) = (b & HB_BTN_FIRE) ? 1.0f : 0.0f;
                    // +0x3C: the vertical input (FUN_18004d7d0 -> the unit control; a Falcon climbs on +1), the
                    // player's template's until s107: a bot pilot never left the ground (0% moving in 3 Falcon seats)
                    *(float*)(act + 0x3C) = hb_vertical(b);
                    uint32_t use = (b & HB_BTN_ACTION) ? 0x100000u : 0u;   // E held (decoded live)
                    // a bot asking for a seat picks nothing up (shared.h hb_use_picks_up; match 221404 at 219.7 s)
                    int seat = hb_seat(b);
                    bool on_foot = unit && *(uint32_t*)(unit + 0x14) == 0xFFFFFFFFu;   // (+0x14: its vehicle)
                    uint32_t loose = hb_use_picks_up(b) && on_foot ? hr_loose_weapon(tls, unit, a.yaw, a.pitch) : 0xFFFFFFFFu;
                    if (loose != 0xFFFFFFFFu) {
                        // a weapon at its feet: interaction slot 0 = {type 2, the weapon} and Use pressed
                        // (+0x40 bits 1 / 21): FUN_18004bc0c -> FUN_180050620 picks it up (unit action 0x2E)
                        *(uint16_t*)(act + 0x54) = 2;
                        *(uint32_t*)(act + 0x54 + 8) = loose;
                        use |= 0x200002u;
                    }
                    if (seat >= 0 && (b & HB_BTN_ACTION) && on_foot) {
                        // on foot by a vehicle: interaction slot 0 = {type 5, seat at +4, the vehicle at +8} and Use
                        // (FUN_180051278: types 5/6/9 -> FUN_18048668c, the unit enters that seat)
                        uint32_t veh = hr_near_vehicle(tls, unit, (b & HB_BTN_TURRET) != 0);
                        if (veh != 0xFFFFFFFFu) {
                            *(uint16_t*)(act + 0x54) = 5;
                            *(int16_t*)(act + 0x54 + 4) = (int16_t)seat;
                            *(uint32_t*)(act + 0x54 + 8) = veh;
                            use |= 0x200002u;
                        }
                    }
                    if (seat < 0 && (b & HB_BTN_ACTION) && unit && *(uint32_t*)(unit + 0x14) != 0xFFFFFFFFu) {
                        // in a seat, getting out: Use pressed (+0x40 bits 1 / 21). FUN_18004bc0c: a unit in a vehicle
                        // (+0x14) and its seat (+0x336) with those bits starts unit action 0xC when the vehicle's seat
                        // state (+8 bit 1) allows; held alone (0x100000) never got out (9 of 12 bot seats). Not while
                        // an enter request (seat >= 0) is still on: in on one tick, out the next
                        use |= 0x200002u;
                    }
                    *(uint32_t*)(act + 0x40) = use;
                    static uint32_t map_prev[HB_MAX_PLAYERS];  // v8 decoded buttons (shared.h)
                    hb_apply_buttons(g_shm, 4, act, HR_ACTION, b, map_prev[i]);
                    map_prev[i] = b;
                }
                if (g_netbots >= 3) hr_net_relay(tls, actions);   // (netrelay: the member bots' input, as written)
            }
            if (tls && gg) hr_film_check(tls, gg, actions);    // (custom, Nov 27) match vs film, tick by tick
        } __except (EXCEPTION_EXECUTE_HANDLER) { g_shm->cmd_fault = 2; }
    }
    o_hr_update(actions);
}

static DWORD tls_index_of(uint8_t* mod) {
    IMAGE_NT_HEADERS64* nt = (IMAGE_NT_HEADERS64*)(mod + ((IMAGE_DOS_HEADER*)mod)->e_lfanew);
    DWORD rva = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_TLS].VirtualAddress;
    if (!rva) return 0;
    IMAGE_TLS_DIRECTORY64* t = (IMAGE_TLS_DIRECTORY64*)(mod + rva);
    return *(DWORD*)t->AddressOfIndex;
}

// (custom, Nov 15) netbots check, log only: does the host read its own bot player adds back? With netbots=2 the
// owner's Xbox friend still saw the bots skate and his team's bots under a red reticle in 5 matches, though every add
// was queued. Every machine applies the queue, the host too, so the host's log shows whether the entries go through:
// FUN_1803c4004 applies one entry (+0 type, +0xB bit 0 applied, +0xC sequence, +0xE bytes); for type 9 FUN_1803a4648
// decodes the record and, unless the stream overran, hands it to FUN_180418ff8, which returns whether it applied.
// Hooked only with netbots on, both calling the game's own first; 300 lines a load at most
static const uintptr_t HR_SQ_APPLY = 0x3C4004, HR_PU_APPLY = 0x418FF8;
typedef char(__fastcall* hr_apply_fn)(uint8_t* p);
static hr_apply_fn o_hr_sq_apply, o_hr_pu_apply;
static uint8_t* g_hr_chk;                       // the haloreach.dll these two are on
static volatile LONG g_hr_chk_left;

static char __fastcall h_hr_sq_apply(uint8_t* el) {
    __try {
        if (el && *(int32_t*)el == 9 && !(el[0xB] & 1) && InterlockedDecrement(&g_hr_chk_left) >= 0)
            logf("netcheck: queue entry type 9 applied, sequence %u, %d bytes", *(uint16_t*)(el + 0xC),
                 (int)*(int16_t*)(el + 0xE));
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return o_hr_sq_apply(el);
}

static char __fastcall h_hr_pu_apply(uint8_t* r) {
    char ok = o_hr_pu_apply(r);
    __try {
        if (r && InterlockedDecrement(&g_hr_chk_left) >= 0) {
            const uint8_t* m = r + 0x10;
            logf("netcheck: player update index %d type %d id %016llx no machine %d machine %02x%02x%02x%02x%02x%02x "
                 "ctl %d user %d team %d/%d wanted %d -> %s", *(int32_t*)r, *(int32_t*)(r + 0xC),
                 (unsigned long long)*(uint64_t*)(r + 4), r[0x20], m[0], m[1], m[2], m[3], m[4], m[5],
                 *(int32_t*)(r + 0x18), *(int32_t*)(r + 0x1C), (int)(int8_t)r[0x28 + 0x78], (int)(int8_t)r[0x28 + 0x79],
                 (int)(int8_t)r[0x28 + 0x52], ok ? "applied" : "refused");
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return ok;
}

// (netbots=3) the host drops its own peer's members whose user slot has no signed-in person (FUN_18038f49c ->
// FUN_180394d48(S, user slot), after a timeout): that would take the bot members out at once. Kept while a match ticks
// (a players update in the last 3 s); after the match the game drops them itself, so no bot member reaches the next
// lobby or match
typedef char(__fastcall* hr_localdrop_fn)(uint8_t* s, int user);
static hr_localdrop_fn o_hr_localdrop;
static uint8_t* g_hr_drop;                      // the haloreach.dll it is on
static uint8_t g_hr_drop_kept[4];               // logged once a match per user slot

static char __fastcall h_hr_localdrop(uint8_t* s, int user) {
    __try {
        if (s && user > 0 && user < 4) {
            int peer = *(int32_t*)(s + 0x4464);
            int index = peer >= 0 && peer <= 16 ? *(int32_t*)(s + 0x1A4 + (size_t)peer * 0x158 + (size_t)user * 4) : -1;
            if (hr_mb_is_bot(s, index)) {
                // (custom, Nov 18) a pause in the players update is not always the match's end: at an Assault's round
                // change (One Bomb, Pinnacle, botcore_pg14.log) the 3 s ran out, every bot member and the stand-in went,
                // and round 2 had 3 bots that never respawned and, on the joined friend's screen, bots skating under a
                // red reticle (no member, no relayed input). MCC builds the post-game results before the game drops
                // the bots at a match's end (every other match that day): until then a pause keeps them. (Nov 18
                // evening, botcore_pg17.log: One Flag on Ivory Tower and Assault on Condemned paused over 30 s at the
                // round change and lost 3 bots each; the limit is now HR_ROUND_PAUSE_MS, only for a match left midway)
                static const ULONGLONG HR_ROUND_PAUSE_MS = 180000;
                ULONGLONG last = g_hr_tick_ms, now = GetTickCount64(), idle = now > last ? now - last : 0;
                long built = report_results_built();
                bool results = built < 0 || built != g_hr_results_at_add;
                if (idle < 3000 || (!results && idle < HR_ROUND_PAUSE_MS)) {
                    if (!g_hr_drop_kept[user]) { g_hr_drop_kept[user] = 1; logf("netmembers: kept bot member %d (user slot %d)", index, user); }
                    static ULONGLONG paused_at;
                    if (idle >= 3000 && paused_at != last) {
                        paused_at = last;
                        logf("netmembers: kept the bot members over a %.1f s pause: no post-game results yet (a round change)",
                             idle / 1000.0);
                    }
                    return 0;
                }
                g_hr_drop_kept[user] = 0;
                logf("netmembers: the match is over: bot member %d (user slot %d) dropped by the game (%.1f s without a "
                     "players update, post-game results %s)", index, user, idle / 1000.0,
                     built < 0 ? "not watched" : results ? "built" : "not built");
                if (g_netbots == 5) {                   // (the stand-ins' bots are no user slot's here)
                    int n = hr_mb_sweep(nullptr, s, true);
                    int k = hr_peer_clear(s, true);
                    logf("netmembers: removed all %d bot member(s) and %d stand-in machine(s)", n, k);
                }
            }
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return o_hr_localdrop(s, user);
}

static void hr_chk_hook(uint8_t* mod) {
    if (g_hr_chk) {                                   // (the dll unloaded: its old code may be gone)
        __try { MH_RemoveHook(g_hr_chk + HR_SQ_APPLY); MH_RemoveHook(g_hr_chk + HR_PU_APPLY); }
        __except (EXCEPTION_EXECUTE_HANDLER) {}
        g_hr_chk = nullptr;
    }
    if (g_hr_drop) {
        __try { MH_RemoveHook(g_hr_drop + HR_MB_LOCALDROP); }
        __except (EXCEPTION_EXECUTE_HANDLER) {}
        g_hr_drop = nullptr;
    }
    if (g_hr_kw) {                                    // (custom, Dec 2) kickwatch's removal hooks, the old load's
        __try { MH_RemoveHook(g_hr_kw + HR_KW_PEER_REMOVE); MH_RemoveHook(g_hr_kw + HR_MB_REMOVE); }
        __except (EXCEPTION_EXECUTE_HANDLER) {}
        g_hr_kw = nullptr;
    }
    if (g_netbots) {
        static const uint8_t pr[8] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C },
                             mr[8] = { 0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83 };
        bool code = !memcmp(mod + HR_KW_PEER_REMOVE, pr, 8) && !memcmp(mod + HR_MB_REMOVE, mr, 8);
        g_hr_kw = mod;                                // (before the hooks run: their callers are named by it)
        if (code && hr_mh_create(mod + HR_KW_PEER_REMOVE, (void*)&h_kw_peer_remove, (void**)&o_kw_peer_remove) == MH_OK) {
            if (hr_mh_create(mod + HR_MB_REMOVE, (void*)&h_kw_mb_remove, (void**)&o_kw_mb_remove) == MH_OK) {
                MH_EnableHook(mod + HR_KW_PEER_REMOVE);
                MH_EnableHook(mod + HR_MB_REMOVE);
                logf("kickwatch: on (the Reach session's machines and members, and every removal, are logged)");
            } else {
                MH_RemoveHook(mod + HR_KW_PEER_REMOVE);
                g_hr_kw = nullptr;
                logf("kickwatch: the removal hooks were not made; the session is still watched");
            }
        } else {
            g_hr_kw = nullptr;
            logf("kickwatch: %s; the session is still watched", code ? "the removal hooks were not made" : "not this haloreach.dll's code, removals not hooked");
        }
    }
    if (g_netbots >= 3) {
        static const uint8_t ld[6] = { 0x48, 0x89, 0x5C, 0x24, 0x18, 0x48 };
        if (!memcmp(mod + HR_MB_LOCALDROP, ld, 6) &&
            hr_mh_create(mod + HR_MB_LOCALDROP, (void*)&h_hr_localdrop, (void**)&o_hr_localdrop) == MH_OK &&
            MH_EnableHook(mod + HR_MB_LOCALDROP) == MH_OK) {
            g_hr_drop = mod;
            logf("netmembers: guarding the bot members while a match runs");
        } else logf("netmembers: the member guard was not hooked: the bot members would be dropped");
    }
    if (!g_netbots) return;
    static const uint8_t sq[6] = { 0x40, 0x53, 0x48, 0x83, 0xEC, 0x20 }, pu[6] = { 0x48, 0x83, 0xEC, 0x28, 0x8B, 0x51 };
    if (memcmp(mod + HR_SQ_APPLY, sq, 6) || memcmp(mod + HR_PU_APPLY, pu, 6)) {
        logf("netcheck: not this haloreach.dll's code, not hooked");
        return;
    }
    if (hr_mh_create(mod + HR_SQ_APPLY, (void*)&h_hr_sq_apply, (void**)&o_hr_sq_apply) != MH_OK) {
        logf("netcheck: the hook was not made, not watching");    // (custom, Nov 27: it said nothing)
        return;
    }
    if (hr_mh_create(mod + HR_PU_APPLY, (void*)&h_hr_pu_apply, (void**)&o_hr_pu_apply) != MH_OK) {
        MH_RemoveHook(mod + HR_SQ_APPLY);
        logf("netcheck: the hook was not made, not watching");
        return;
    }
    MH_EnableHook(mod + HR_SQ_APPLY);
    MH_EnableHook(mod + HR_PU_APPLY);
    g_hr_chk = mod;
    g_hr_chk_left = 300;
    logf("netcheck: watching the player updates this machine applies");
}

// called from botcore's main loop: hook halo3.dll when it is loaded (again)
void reach_watch() {
    uint8_t* h3 = (uint8_t*)GetModuleHandleW(L"haloreach.dll");
    if (!h3) return;
    bool hooked = false;
    __try { hooked = h3 == g_hr && !memcmp(h3 + HR_PLAYERS_UPDATE, g_hr_patch, 5); }
    __except (EXCEPTION_EXECUTE_HANDLER) { hooked = false; }
    if (hooked) hr_tp_hook(h3);                       // (custom, Nov 24) third person's camera hooks, once it is on
    if (hooked) hr_kw_tick();                         // (custom, Dec 2) kickwatch: the session, logged when it changes
    if (hooked) return;
    Sleep(500);
    if ((uint8_t*)GetModuleHandleW(L"haloreach.dll") != h3) return;
    if (g_hr) MH_RemoveHook(g_hr + HR_PLAYERS_UPDATE);
    hr_tp_unhook();                                   // (custom, Nov 24) third person's, if they were on
    fp_forget();                                      // (custom, Nov 24) the old load's seats are gone with it
    g_hr = h3;
    g_hr_tls_index = tls_index_of(h3);
    for (int i = 0; i < HB_MAX_PLAYERS; i++) g_shm->bot_player_index[i] = -1;
    if (hr_mh_create(h3 + HR_PLAYERS_UPDATE, (void*)&h_hr_update, (void**)&o_hr_update) != MH_OK ||
        MH_EnableHook(h3 + HR_PLAYERS_UPDATE) != MH_OK) {
        logf("h3 hook failed at %p", h3);
        return;
    }
    memcpy(g_hr_patch, h3 + HR_PLAYERS_UPDATE, 5);
    logf("reach hooks on at haloreach %p: players update +0x%llx, tls index %lu", h3,
         (unsigned long long)HR_PLAYERS_UPDATE, g_hr_tls_index);
    hr_chk_hook(h3);                                  // (netbots=: the log-only check)
    hr_tp_hook(h3);                                   // (custom, Nov 24) third person's camera hooks, if it is on
}
