// Shared memory between the in-game DLL (botcore.dll) and the Python brain.
// The brain writes one action per bot each tick; the DLL copies them into the game.
#pragma once
#include <math.h>
#include <stdint.h>
#include <string.h>

#define HB_SHM_NAME L"Local\\HaloMCCBots31"   // renamed per build while old DLLs stay loaded
#define HB_MAGIC 0x54424248u  // "HBBT"
#define HB_VERSION 13
#define HB_MAX_PLAYERS 16
#define HB_BTN_MAP 32         // v8: decoded buttons, all games together (hb_btn_entry.game)

#pragma pack(push, 1)
struct hb_action {          // mirrors Halo CE player_action
    float forward, strafe;  // -1..1, strafe +1 = left
    float yaw, pitch;       // radians
    uint32_t buttons;       // HB_BTN_*
    uint32_t seq;           // 0 = brain has not driven this bot yet (DLL leaves its input alone)
};

enum : uint32_t {
    HB_BTN_FIRE = 1 << 0, HB_BTN_JUMP = 1 << 1, HB_BTN_CROUCH = 1 << 2, HB_BTN_GRENADE = 1 << 3,
    HB_BTN_MELEE = 1 << 4, HB_BTN_ACTION = 1 << 5, HB_BTN_RELOAD = 1 << 6,
    HB_BTN_EQUIPMENT = 1 << 7,  // v8: use equipment / armor ability
    HB_WEAPON_SHIFT = 8,    // bits 8-10: desired weapon slot + 1 (0 = keep the current one)
    HB_BTN_SPRINT = 1 << 11,    // v8: Halo 4's sprint
    HB_ZOOM_SHIFT = 12,         // bits 12-13: scope level wanted, 0 none, 1 first, 2 second (brain Action.zoom)
    HB_SEAT_SHIFT = 14,         // bits 14-17: vehicle seat wanted + 1 with ACTION held (Reach: the enter-seat interaction)
    HB_BTN_TURRET = 1 << 18,    // ... in the gun riding on the vehicle (a Warthog's turret is its own vehicle)
    HB_VERT_SHIFT = 19,         // bits 19-20: a hovering aircraft's vertical input (Reach's Falcon): 0 none, 1 up (+1),
                                // 2 down (-1), 3 hold (+0.5); hb_vertical()
    HB_BTN_FIRE2 = 1 << 21,     // a vehicle's second weapon (a Banshee's bomb, Reach's fuel rod): reaches a game only
                                // through its decoded button table (maps/_inputs/<game>.json "fire2", hb_apply_buttons)
    HB_BTN_CYCLE = 1 << 22,     // a press of the weapon cycle (Reach: the Banshee's fuel rod is cycled to); decoded table only
    HB_BTN_ABILITY = 1 << 23,   // with EQUIPMENT: a hold-mode armor ability held (Reach action +0x08 bit 8, maps/_inputs/
                                // reach.json "ability"; the brain sends it only for kinds whose tag is in hold mode).
                                // Decoded table only (hb_apply_buttons): no build needed for it to reach the game
    HB_TARGET_SHIFT = 24,       // bits 24-28: the player index + 1 a sword / hammer / melee press locks onto (0 none): the
                                // red reticle's target the game's lunge needs in the action (hb_target; issue #3)
    HB_BTN_TRICK = 1u << 29,    // (custom, Dec 2) an aircraft's trick (Reach's Banshee: +0x08 bit 20, maps/_inputs/reach.json
                                // "trick"). Decoded table only (hb_apply_buttons): no build needed for it to reach the game
};
static inline int hb_target(uint32_t buttons) { return (int)((buttons >> HB_TARGET_SHIFT) & 31) - 1; }

// Which loose weapon a bot's Use picks up (Reach: botcore fills the pickup interaction itself). Of the weapons lying
// within reach (1.0 u across, 1 u up or down from the feet), the one nearest the view line when one lies within 0.6 rad
// of it (a person's Use takes what he looks at: the brain's take puts the view on the core, a flag, a bomb), else the
// nearest within 0.6 u (walking over guns). -1: none. The nearest-within-0.6-u rule alone swapped a Spire runner's
// rifle for a gun lying by the core while it looked at the core 0.85 u off, then left it 0.62 u from the core with Use
// doing nothing (live; this morning's 45 s at 0.62 u was the same radius).
static inline int hb_pick_loose(const float (*pos)[3], int n, const float feet[3], float yaw, float pitch) {
    const float vx = cosf(pitch) * cosf(yaw), vy = cosf(pitch) * sinf(yaw), vz = sinf(pitch);
    int view = -1, nearest = -1;
    float best_view = 0.6f, best_d2 = 0.6f * 0.6f;
    for (int i = 0; i < n; i++) {
        float dx = pos[i][0] - feet[0], dy = pos[i][1] - feet[1], dz = pos[i][2] - feet[2];
        float d2 = dx * dx + dy * dy;
        if (d2 > 1.0f || dz <= -1.0f || dz >= 1.0f) continue;
        if (d2 < best_d2) { best_d2 = d2; nearest = i; }
        float ez = dz - 0.62f, len = sqrtf(d2 + ez * ez);           // from the eye
        if (len < 1e-3f) continue;
        float c = (dx * vx + dy * vy + ez * vz) / len;
        float ang = acosf(c > 1.0f ? 1.0f : c < -1.0f ? -1.0f : c);
        if (ang < best_view) { best_view = ang; view = i; }
    }
    return view >= 0 ? view : nearest;
}

// The seat a bot asks for (HB_SEAT_SHIFT bits, -1 none), and whether its Use picks up a loose weapon (Reach): never
// while it asks for a seat
static inline int hb_seat(uint32_t buttons) { return (int)((buttons >> HB_SEAT_SHIFT) & 15) - 1; }
// (custom, Nov 8) Halo 4: this seat number asks for one of an enemy vehicle's boarding / hijack spots, not a seat
// (h4f.cpp f_board; the brain's vehicles.H4_BOARD_SEAT)
static const int HB_SEAT_BOARD = 14;
static inline bool hb_use_picks_up(uint32_t buttons) { return (buttons & HB_BTN_ACTION) && hb_seat(buttons) < 0; }

// A weapon a bot's Use may take by what it rides on (its parent's object type, -1 none): never one in someone's hands
// or on a vehicle (0 biped, 1 vehicle), as Halo 3's h3_pickup_target; a marker's or a stand's yes (Oddball's ball, a
// flag). Reach took a vehicle's own weapon. Every game's Use picks up on foot only: seated, Use is the way out
static inline bool hb_loose_parent_ok(int parent_type) { return parent_type != 0 && parent_type != 1; }

// The vertical input a level stands for (Reach action +0x3C, decoded live with tools/falcon_probe.py: +1 climbed a
// Falcon 6.8 u in 6 s after a 2 s spool-up, 0 sinks it about 1.5 u/s, +0.5 held its height within 0.8 u flying forward)
static inline float hb_vertical(uint32_t buttons) {
    static const float level[4] = {0.0f, 1.0f, -1.0f, 0.5f};
    return level[(buttons >> HB_VERT_SHIFT) & 3];
}

// v8: a button decoded for one game (tools/decode_buttons.py -> maps/_inputs/<game>.json, written here
// by the brain at start): while a bot holds btn (or on the press tick only, press_only), these mask
// bits are set in the u64 at action + off; they are cleared first, so a skilled player's presses in
// the template action never reach a bot
struct hb_btn_entry { uint32_t btn; uint16_t off; uint8_t press_only; uint8_t game; uint64_t mask; };

// ADD_BOT arg: machine | team << 8 (team 0 red, 1 blue, 0xFF = game default); result: player handle.
// ADOPT arg: player index of an existing bot. SET_TEAM arg: player index | team << 8 (takes
// effect on the next spawn). SET_LOADOUT arg (Reach, Halo 4, H2A): bot player index | slot << 8, the
// slot a player_loadout_request carries (used at the next spawn); result: the slot, -1 refused.
enum : uint32_t { HB_CMD_NONE = 0, HB_CMD_ADD_BOT = 1, HB_CMD_ADOPT = 2, HB_CMD_SET_TEAM = 3,
                  HB_CMD_SET_LOADOUT = 4 };

struct hb_shared {
    uint32_t magic, version;
    uint32_t dll_alive;         // DLL heartbeat (its own thread)
    uint32_t brain_alive;       // brain heartbeat
    uint32_t game_tick;         // counted in the game-tick hook (game thread)
    int32_t  bot_player_index[HB_MAX_PLAYERS];  // bot slot -> player index, -1 = slot unused
    hb_action actions[HB_MAX_PLAYERS];
    char     status[256];       // last DLL status line, for the brain's log
    // v2: commands, run on the game thread at the next tick
    uint32_t cmd, cmd_seq, cmd_done_seq;
    int32_t  cmd_arg;           // e.g. machine index for ADD_BOT
    int64_t  cmd_result;        // e.g. new player handle, or -1
    uint32_t cmd_fault;         // 1 if the call raised an exception (caught)
    // v4: the Bots tab (overlay in the CE custom game lobby) settings, also saved in botcore.ini
    uint32_t bots_enabled;      // 1 = fill teams with bots when a match starts
    uint32_t red_players, blue_players;   // wanted team sizes, people included
    uint32_t difficulty;        // 0 easy (novice) .. 3 legendary (top), 4 mixed, 5 scaling, 6 demon, 7 blind, 8 tactician, 9 mythic, 10 noble
    uint32_t settings_seq;      // bumped on every change
    // v5: ADD_BOT name (empty = "Bot N")
    wchar_t  cmd_name[16];
    // v6: which game the hooks are in (1 CE, 2 H2, 3 H3), action decoding aids
    uint32_t game;
    uint32_t dbg_seq;           // bumped when dbg_action is refreshed
    uint8_t  dbg_action[0x100]; // H2 / H3: player 0's raw action this tick (0x60 / 0x88 bytes)
    uint32_t h2_raw_valid;      // 1 = use h2_raw_action as the base of every bot action (H2);
                                // 2 = send it as is, no fields from hb_action (H3 decoding)
    uint8_t  h2_raw_action[0x100];   // v7: 0x100 (was 0x60)
    uint8_t  dbg_big[0x400];         // player 0's whole action for games with bigger ones (ODST 0x240)
    // LiDAR mode (Bots tab): fill the match with mapping bots (tools/lidar.py) instead of fighters
    uint32_t lidar_mode;
    uint32_t lidar_players;          // wanted players in all, people included (2..16)
    // a notice drawn over the game for a few seconds (LiDAR: "JUMP LEARNED|..."): title|line
    uint32_t notice_seq;             // bumped after notice is written
    char     notice[128];
    // v8: decoded buttons (hb_btn_entry); btn 0 = an empty entry
    uint32_t btn_map_seq;
    hb_btn_entry btn_map[HB_BTN_MAP];
    // v9: the next ADD_BOT's look (its own armor and colours, brain/looks.py): for game cmd_look_game (0 = none,
    // the copy of the player's), byte k of the bot's configuration from cmd_look_off on is cmd_look[k] where
    // cmd_look_mask[k] is set. The add clears cmd_look_game. cmd_look_game | HB_LOOK_ROLL (Reach, s74): roll the
    // bot's armor from the game's own Armory instead, seed = cmd_look[0..3], slot mask = cmd_look[4..5]; v10: the
    // Halo 4 / H2A (s84): cmd_look[8] = the armor effect value for the appearance block's +0x40 (0xFF = keep);
    // slots in cmd_look[6..7] get the catalog's first item, the game's "none" (armor effects off: a bot is made
    // from the player's configuration and kept his flames); cmd_look[9] = n, then n (u16 configuration offset, u8
    // value) at cmd_look[10 + 3k] laid over the rolled configuration (Halo 4 colours and visor)
    uint32_t cmd_look_game;
    uint32_t cmd_look_off;
    uint8_t  cmd_look[64];
    uint8_t  cmd_look_mask[64];
    // v10: the next ADD_BOT's clan tag (bot_profiles.ini), shown in MCC's post-game report (native/report.cpp)
    wchar_t  cmd_clan[8];
    // v11: its MCC emblem (brain/emblems.py): foreground, background, primary, secondary and background colour ids,
    // what MCC shows for it in every game's scoreboard and the post-game report; foreground 0 = none sent
    uint16_t cmd_emblem[5];
    // v12: where a bot respawns, by player index (Reach Invasion: the spawns a person is offered, brain/invasion.py
    // honor_spawn): x, y, z, yaw, written by the brain while the bot is dead, then spawn_seq bumped; botcore moves
    // the bot's next unit there on its first tick (reach.cpp hr_spawn_moves) and copies spawn_seq to spawn_done. A NaN
    // x calls a sent target off (the bot stays where the game spawns it)
    float    spawn_at[HB_MAX_PLAYERS][4];
    uint32_t spawn_seq[HB_MAX_PLAYERS];
    uint32_t spawn_done[HB_MAX_PLAYERS];
    // v13: reserved (once a typed chat line; kept so the offsets after it stay put). ui_up (was chat_seq): 1 while
    // the bug report window is open over a match (overlay.cpp), else 0
    uint32_t ui_up;
    // (custom, Dec 5: was chat[64], unused) by bot slot, the player its action's view tracks and the game tick its aim was
    // worked out for (hb_track_*): bits 0-4 player index + 1 (0 none), 5-15 the brain's read tick (game_tick, low 11
    // bits), 16-19 its lead on him in ticks, 20-23 its lead on its own motion in ticks (15: no tick sent), 24-31 the
    // action's seq (low 8 bits). Written by the brain before the action (tools/botctl.py act, track_word), so a word whose
    // seq is not the action's is an older one. Reach carries the view along him from that tick (hb_carry_tick; pg68 read
    // a first layout, seq << 8 | player + 1, and carries nothing of this one)
    uint32_t aim_track[HB_MAX_PLAYERS];
};
#pragma pack(pop)
static_assert(sizeof(hb_shared) == 3622, "shared memory layout changed: update tools/botctl.py (SIZE, OFF_*)");

// v12: is a bot's unit moved to its spawn target this tick (reach.cpp hr_spawn_moves; tests/test_spawn_take.cpp)? A new
// unit (not none, not last tick's) with a target sent since the last one taken. While the bot is dead the target waits;
// while it lives whatever is sent is dropped (done = seq), so only a target sent while it was dead moves it
static inline bool hb_spawn_take(uint32_t unit, uint32_t* last_unit, uint32_t seq, uint32_t* done) {
    bool fresh = unit != 0xFFFFFFFFu && unit != *last_unit;
    *last_unit = unit;
    if (unit == 0xFFFFFFFFu) return false;
    bool take = fresh && seq != *done;
    *done = seq;
    return take;
}


static const uint32_t HB_LOOK_ROLL = 0x100;

// apply the decoded buttons of this game to a bot's action (size bytes); prev = its buttons last tick v9: the
// next ADD_BOT's own look over the configuration (or network record) it is made from, when the brain sent one
// for this game; consumed by the add (the next bot has its own) every copy of the player's player identifier in
// a bot's configuration becomes the bot's own, at any alignment (live: Halo 3 keeps a second copy at +0x78, and
// MCC's post-game report named every bot after the player)
static inline void hb_replace_id(uint8_t* cfg, size_t size, uint64_t person, uint64_t bot) {
    if (!person || person == bot) return;
    for (size_t k = 0; k + 8 <= size; k++)
        if (!memcmp(cfg + k, &person, 8)) { memcpy(cfg + k, &bot, 8); k += 7; }
}

static inline void hb_apply_look(hb_shared* m, uint32_t game, uint8_t* cfg, size_t size) {
    if (m->cmd_look_game == game)
        for (uint32_t k = 0; k < 64; k++)
            if (m->cmd_look_mask[k] && m->cmd_look_off + k < size) cfg[m->cmd_look_off + k] = m->cmd_look[k];
    m->cmd_look_game = 0;
}

static inline void hb_apply_buttons(const hb_shared* m, uint32_t game, uint8_t* act, size_t size,
                                    uint32_t now, uint32_t prev) {
    for (int k = 0; k < HB_BTN_MAP; k++) {
        const hb_btn_entry& e = m->btn_map[k];
        if (!e.btn || e.game != game || (size_t)e.off + 8 > size) continue;
        uint64_t* w = (uint64_t*)(act + e.off);
        *w &= ~e.mask;
        if ((now & e.btn) && !(e.press_only && (prev & e.btn))) *w |= e.mask;
    }
}

// The scope level a bot wants as the action's zoom field holds it: -1 none, 0 first level, 1 second. An
// absolute level in CE, Halo 2 and Halo 3: CE's unit control writes its +8 into the unit's +0x301 every tick
// (ghidra/ce_uc.c), Halo 2's network decoder reads "zoom-level" - 1 into +0x2A (ghidra/h2_actdec.c), Halo 3's
// input copies +0x4A into the unit control, which writes it to the unit's +0x299 (ghidra/h3_input.c).
static inline int16_t hb_zoom_index(uint32_t buttons) {
    uint32_t z = (buttons >> HB_ZOOM_SHIFT) & 3;
    return (int16_t)(z == 0 ? -1 : z == 1 ? 0 : 1);      // 3 is never sent: the second level at most
}

// Writes it at the game's zoom field (CE's 0x30-byte action +0x1C, Halo 2 +0x2A, Halo 3 +0x4A). False, nothing
// written, for a game whose field is not decoded yet (Reach, ODST, H2A, Halo 4) or a buffer too short.
static inline bool hb_set_zoom(uint32_t game, uint8_t* act, size_t size, uint32_t buttons) {
    size_t off = game == 1 ? 0x1C : game == 2 ? 0x2A : game == 3 ? 0x4A : 0;
    if (!off || off + 2 > size) return false;
    *(int16_t*)(act + off) = hb_zoom_index(buttons);
    return true;
}


// (custom, Dec 5: the owner's "I want the aim to always be exactly how theyre set") the view kept on its man between brain
// passes. The brain sends each bot's view once a pass and the game holds it every tick until the next: in a 4v4 the
// median pass took 46 ms and 11.8% over 100 ms (logs/trace_reach_forge_halo_20261205-000918), and hits fell from 65% of
// shots after quick passes to 32% after slow ones, the crosshair left where he was. The brain's aim already follows his
// place every tick and re-judges only his velocity, lead and error at its tier's pace (brain/bot.py Aim.step), so
// moving the aim point with his and our own motion since the action came keeps the tier's error and lead (offsets
// from him) and only takes out the wait. Pure, so tested on its own (tools/test_aim_carry.py builds
// native/test_aim_carry.cpp)
#define HB_CARRY_TICKS 18          // game ticks (0.3 s at 60) a view is carried after its action; then held (a stall)
#define HB_CARRY_TURN 0.15f        // rad a tick at most (9 rad/s: the hand's own limit on a target, Aim.step)
#define HB_CARRY_JUMP 2.0f         // u in one tick: a teleport or respawn, not a move: carrying stops
#define HB_CATCHUP_TICKS 45        // (Dec 5, 2b) ticks (0.75 s) at most between the aim's tick and its action's arrival that
                                   // the view is caught up over (older: carried from the arrival only, as pg68)
#define HB_CATCHUP_MAX 0.35f       // rad: a catch-up turning the view more than this is not made (a wrong place read)

// the aim-track word (shared.h aim_track)
static inline int hb_track_target(uint32_t w) { return (int)(w & 31) - 1; }
static inline uint32_t hb_track_read(uint32_t w) { return (w >> 5) & 0x7FF; }
static inline uint32_t hb_track_lead_t(uint32_t w) { return (w >> 16) & 15; }
static inline uint32_t hb_track_lead_s(uint32_t w) { return (w >> 20) & 15; }
static inline bool hb_track_seq_ok(uint32_t w, uint32_t seq) { return (w >> 24) == (seq & 0xFF); }
// the full tick of an 11-bit read tick at or before `now` (within 2048 ticks)
static inline uint32_t hb_track_tick(uint32_t now, uint32_t read11) { return now - ((now - read11) & 0x7FF); }

static inline float hb_wrap(float a) {
    while (a > 3.14159265f) a -= 6.28318531f;
    while (a < -3.14159265f) a += 6.28318531f;
    return a;
}

// the view (yaw, pitch) along a line `range` long, its far end moved by dt and its eye by ds: the new angles to that end
static inline void hb_aim_carry(float yaw, float pitch, float range, const float ds[3], const float dt[3], float* oy,
                                float* op) {
    float cp = cosf(pitch);
    float vx = cp * cosf(yaw) * range + dt[0] - ds[0];
    float vy = cp * sinf(yaw) * range + dt[1] - ds[1];
    float vz = sinf(pitch) * range + dt[2] - ds[2];
    float h = sqrtf(vx * vx + vy * vy);
    *oy = yaw + hb_wrap(atan2f(vy, vx) - yaw);
    *op = atan2f(vz, h > 1e-6f ? h : 1e-6f);
}

struct hb_carry {                  // one bot's carry
    uint32_t seq, shooter, target, tick0;
    float s0[3], t0[3], sp[3], tp[3], range, yaw, pitch;
    int on;                        // 0 its action as sent, 1 carried, 2 held where the carry stopped
};

// This tick's view for a bot: seq its action's (a new one starts again from it), ok its action names a live man it
// tracks and the bot is on foot (the caller's checks), shooter / target their objects (a new life: stop), s / t their
// places now (the target's vehicle's when he rides), yaw / pitch its action's. (Dec 5, 2b) s_ref / t_ref: their places
// at the ticks the brain worked its aim out for (null: unknown), when its action comes in: the view is caught up at once
// from there (the bot strafed on and he moved while the brain thought: 0 of 20 shots hit after 300+ ms passes,
// logs/trace_reach_forge_halo_20261205-015112), then carried as before
static inline void hb_carry_tick(hb_carry* c, uint32_t seq, int ok, uint32_t tick, uint32_t shooter, const float s[3],
                                 uint32_t target, const float t[3], float yaw, float pitch, float* oy, float* op,
                                 const float* s_ref = nullptr, const float* t_ref = nullptr) {
    *oy = yaw; *op = pitch;
    if (seq != c->seq) {
        const float* s0 = ok && s_ref ? s_ref : s;
        const float* t0 = ok && t_ref ? t_ref : t;
        float r = sqrtf((t0[0] - s0[0]) * (t0[0] - s0[0]) + (t0[1] - s0[1]) * (t0[1] - s0[1]) +
                        (t0[2] - s0[2]) * (t0[2] - s0[2]));
        c->seq = seq; c->shooter = shooter; c->target = target; c->tick0 = tick; c->range = r;
        c->on = ok && r > 0.5f ? 1 : 0;
        memcpy(c->s0, s0, 12); memcpy(c->t0, t0, 12); memcpy(c->sp, s, 12); memcpy(c->tp, t, 12);
        c->yaw = yaw; c->pitch = pitch;
        if (c->on && (s0 != s || t0 != t)) {
            float ds[3] = {s[0] - s0[0], s[1] - s0[1], s[2] - s0[2]};
            float dt[3] = {t[0] - t0[0], t[1] - t0[1], t[2] - t0[2]};
            float ny, np;
            hb_aim_carry(yaw, pitch, r, ds, dt, &ny, &np);
            if (fabsf(hb_wrap(ny - yaw)) <= HB_CATCHUP_MAX && fabsf(np - pitch) <= HB_CATCHUP_MAX) {
                c->yaw = ny; c->pitch = np;          // (caught up: carried on from the aim's own tick)
            } else {                                 // (too far: from now, as pg68)
                memcpy(c->s0, s, 12); memcpy(c->t0, t, 12);
                c->range = sqrtf((t[0] - s[0]) * (t[0] - s[0]) + (t[1] - s[1]) * (t[1] - s[1]) +
                                 (t[2] - s[2]) * (t[2] - s[2]));
                c->on = c->range > 0.5f ? 1 : 0;
            }
        }
        *oy = c->yaw; *op = c->pitch;
        return;
    }
    if (c->on == 0) return;
    if (c->on == 1) {
        float jt = fabsf(t[0] - c->tp[0]) + fabsf(t[1] - c->tp[1]) + fabsf(t[2] - c->tp[2]);
        float js = fabsf(s[0] - c->sp[0]) + fabsf(s[1] - c->sp[1]) + fabsf(s[2] - c->sp[2]);
        if (!ok || shooter != c->shooter || target != c->target || tick - c->tick0 > HB_CARRY_TICKS ||
            jt > HB_CARRY_JUMP || js > HB_CARRY_JUMP) {
            c->on = 2;
        } else {
            float ds[3] = {s[0] - c->s0[0], s[1] - c->s0[1], s[2] - c->s0[2]};
            float dt[3] = {t[0] - c->t0[0], t[1] - c->t0[1], t[2] - c->t0[2]};
            float ny, np;
            hb_aim_carry(yaw, pitch, c->range, ds, dt, &ny, &np);
            float dy = hb_wrap(ny - c->yaw), dp = np - c->pitch;
            dy = dy > HB_CARRY_TURN ? HB_CARRY_TURN : dy < -HB_CARRY_TURN ? -HB_CARRY_TURN : dy;
            dp = dp > HB_CARRY_TURN ? HB_CARRY_TURN : dp < -HB_CARRY_TURN ? -HB_CARRY_TURN : dp;
            c->yaw += dy; c->pitch += dp;
            memcpy(c->sp, s, 12); memcpy(c->tp, t, 12);
        }
    }
    *oy = c->yaw; *op = c->pitch;
}
