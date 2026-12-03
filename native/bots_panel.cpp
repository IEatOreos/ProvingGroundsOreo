// bots_panel.cpp: the BOTS panel over MCC's custom game lobby (see bots_panel.h).
//
// Design (docs/HANDOFF.md; the Master of UI/UX guide's loop):
//   tasks   set bots up fast (Quick setup: teams x bots per team x difficulty, confirmed with the count);
//           move bots between teams (drag a row onto a team, the inspector's team chips, Ctrl+Left/Right,
//           right-click > Move to); tune one bot (difficulty, play style, name); turn bots off; LiDAR.
//   layout  header (title, game, on/off) > toolbar (summary, roster actions) > team cards in a grid (up to
//           four a row) beside the inspector > footer (difficulty for everyone, limits, Done).
//   states  bots off, LiDAR on, empty, full (15 bots + you = the game's 16), a bot selected, dragging,
//           Halo: CE (two teams), eight teams, long names, confirmations before replacing or clearing.
//   style   MCC's dark blue panels, one accent, team colours only where they mean a team, Bahnschrift at
//           a fixed type scale (34 / 21 / 18 px at 1080p, nothing under 18), a 4-8-12-16-24 spacing scale.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <objbase.h>
#include <wincodec.h>                                    // (custom, Nov 11: MCC's nameplate PNGs, read with WIC)
#undef small                                             // (rpcndr.h's: a ui::button parameter)
#include "bots_panel.h"
#include "armory.h"                                      // (custom, Nov 19: the player's own Spartan, Armory-dressed)
#include "skill_rating.h"                                // (custom, Nov 23: the teams dealt by skill rating)
#include "model_view.h"
#include "ui_layout.h"
#include <ctype.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <algorithm>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include "third_party/imgui/imgui.h"
#include "third_party/imgui/imgui_internal.h"             // (SetKeyOwner: the 3D view keeps its arrow keys)

// overlay.cpp: the lobby open is Firefight's; bots_panel sets which by the lobby's title: 2 Reach's, 1 ODST's.
// (upstream 0.3.0, build 20261114-0323, GitHub #28: Classic Firefight takes up to 7 bot teammates) Reach's custom
// Firefight holds 8 players since MCC's July 2023 update: you and up to 7 bots. (custom, Nov 24) all on your team, as
// before: his Spartan and Elite teams (Versus) are not taken, their brain is not ported; ODST keeps 4 players (you and
// 3 bots: more crashed ODST, Oct 25)
int hb_panel_firefight = 0;
static const int FF_REACH_BOTS = 7, FF_ODST_BOTS = 3;
static int ff_bots() { return hb_panel_firefight == 2 ? FF_REACH_BOTS : FF_ODST_BOTS; }   // (Firefight: its bots at most)
static int roster_cap() { return hb_panel_firefight ? ff_bots() : HB_ROSTER_MAX; }

// ------------------------------------------------------------------ tables
static const char* TEAM_NAME[HB_TEAMS_MAX] = { "Red", "Blue", "Green", "Orange", "Purple", "Gold", "Brown", "Pink" };
static const ImU32 TEAM_COL[HB_TEAMS_MAX] = {
    IM_COL32(229, 72, 60, 255), IM_COL32(61, 134, 230, 255), IM_COL32(72, 184, 92, 255), IM_COL32(240, 138, 44, 255),
    IM_COL32(154, 90, 214, 255), IM_COL32(229, 191, 60, 255), IM_COL32(154, 106, 60, 255), IM_COL32(229, 106, 174, 255) };
// 4 Scaling: a difficulty of its own, no rank. 5 Demon (custom): fixed Legendary under its own name (brain/profiles.py)
// 6 Blind (custom, Nov 10): Legendary with its aim and hands drawn per bot toward Demon's (brain/profiles.py BLIND)
// 7 Tactician (custom, Nov 10): Legendary's game sense, its aim and hands between Heroic's and Legendary's
// (brain/profiles.py TACTICIAN)
// 8 Mythic (custom, Nov 13): Legendary with its aim and hands halfway to Demon's and Demon's eyes (brain/profiles.py MYTHIC)
// 9 Noble (custom, Nov 20): the testing difficulty, Demon's base under its own name (brain/profiles.py NOBLE); in game only
static const char* TIER_NAME[HB_TIERS] = { "Easy", "Normal", "Heroic", "Legendary", "Scaling", "Demon", "Blind", "Tactician",
                                           "Mythic", "Noble", "Experimental" };
// 10 Experimental (custom, Dec 3): Noble's base under its own name, trained from its live matches against Noble
static const ImU32 SCALE_COL = IM_COL32(196, 206, 216, 255);   // neutral: no rank colour
static const ImU32 DEMON_COL = IM_COL32(200, 30, 60, 255);     // custom: deep crimson
static const ImU32 BLIND_COL = IM_COL32(168, 92, 220, 255);    // custom: violet, between Legendary and Demon
static const ImU32 TACT_COL = IM_COL32(64, 196, 180, 255);     // custom: teal, its own (the brain, not the hands)
static const ImU32 MYTHIC_COL = IM_COL32(232, 62, 132, 255);   // custom: rose, between Legendary's red and Demon's crimson
static const ImU32 NOBLE_COL = IM_COL32(222, 178, 72, 255);    // custom: old gold, its own (the testing difficulty)
static const ImU32 EXPER_COL = IM_COL32(90, 214, 230, 255);    // custom (Dec 3): cyan, Experimental's own
static const ImU32 TIER_COL[HB_TIERS] = { IM_COL32(95, 224, 138, 255), IM_COL32(110, 200, 255, 255),
                                          IM_COL32(255, 154, 61, 255), IM_COL32(255, 91, 75, 255), SCALE_COL, DEMON_COL,
                                          BLIND_COL, TACT_COL, MYTHIC_COL, NOBLE_COL, EXPER_COL };
// brain/profiles.py TIERS, CRAFT and REACTION: what each level knows and does (Scaling: brain/scaling.py)
static const char* SCALE_ABOUT = "A difficulty of its own. Legendary's game sense, with reaction, aim and turn speed set "
                                 "by your K/D: after every game they rise or fall, without limit, until your games even "
                                 "out.";
static const char* DEMON_ABOUT = "Plays exactly like Legendary: the same aim, reactions, decisions and game sense, "
                                 "under its own name.";
static const char* BLIND_ABOUT = "Legendary's game sense, with its own uneven hands: each bot's reaction, aim, tracking, "
                                 "flicks, decisions and turn speed are rolled between Legendary's and nearly Demon's, "
                                 "like a real player's strengths.";
static const char* TACT_ABOUT = "Legendary's game sense and decisions: map control, power weapons timed, teamwork, "
                                "side routes and backing off when outnumbered. Its aim and reactions sit between "
                                "Heroic's and Legendary's: it wins by where it is, not by its shot.";
static const char* MYTHIC_ABOUT = "Between Legendary and Demon. Legendary's game sense, with its reactions, aim and "
                                  "decisions halfway to Demon's, and Demon's eyes: a wider view and every motion tracker "
                                  "dot noticed.";
static const char* NOBLE_ABOUT = "The testing difficulty. Starts as an exact copy of Demon, under its own name, and "
                                 "changes as it is trained.";
static const char* EXPER_ABOUT = "Experimental. Starts as an exact copy of Noble, under its own name, and learns from "
                                 "its matches against Noble.";
static const char* TIER_ABOUT[HB_TIERS] = {
    "Plays for itself. Reacts a beat slower than a good player, never jumps, walks straight at you and fights in "
    "the open. No motion tracker, no teamwork. You should win most fights.",
    "Reacts like a good player. Strafes, jumps now and then, uses side routes and backs off from a losing fight. "
    "Watches the motion tracker and follows the team plan about half the time.",
    "Reacts faster than most players. Jump shots, jukes when hit, recharges behind cover, shoots with its team and "
    "knows when power weapons come back.",
    "Reacts about a third faster than a good player and uses everything: focus fire with the team, sneaky routes, "
    "constant awareness and every power weapon and respawn timed.",
    SCALE_ABOUT, DEMON_ABOUT, BLIND_ABOUT, TACT_ABOUT, MYTHIC_ABOUT, NOBLE_ABOUT,
    EXPER_ABOUT };
// brain/profiles.py PERSONALITIES order (rusher, camper, flanker, objector, spammer, grudger, sniper, wheelman: Nov 13)
static const char* STYLE_KEY[HB_STYLES] = { "rusher", "camper", "flanker", "objector", "spammer", "grudger", "sniper",
                                            "wheelman", "any" };
static const char* STYLE_NAME[HB_STYLES] = { "Rusher", "Camper", "Flanker", "Objective", "Grenadier", "Grudge", "Sniper",
                                             "Wheelman", "Any style" };
static const char* STYLE_ABOUT[HB_STYLES] = {
    "Pushes in and fights up close.", "Holds a spot and waits for you.", "Comes at you from the side.",
    "Plays the flag, ball or hill first.", "Throws a lot of grenades.", "Hunts whoever killed it last.",
    "Stays back at long range.", "Always goes for a vehicle, a Warthog first, and keeps driving.",
    "The brain picks one each match." };
static const char* TITLE_NAME[9] = { "", "HALO: CE", "HALO 2", "HALO 3", "", "HALO: REACH", "HALO 2: ANNIVERSARY", "HALO 4",
                                     "HALO 3: ODST" };   // (8: ODST, Firefight only: overlay.cpp title_of)

static const char* TIER_KEY[HB_TIERS] = { "novice", "average", "strong", "top", "scaling", "demon", "blind", "tactician",
                                          "mythic", "noble", "experimental" };
const char* team_name(int t) { return t >= 0 && t < HB_TEAMS_MAX ? TEAM_NAME[t] : "?"; }
uint32_t team_colour(int t) { return TEAM_COL[t >= 0 && t < HB_TEAMS_MAX ? t : 0]; }   // (the lobby's bot rows)
const char* tier_name(int t) { return t >= 0 && t < HB_TIERS ? TIER_NAME[t] : "?"; }
const char* tier_key(int t) { return t >= 0 && t < HB_TIERS ? TIER_KEY[t] : "top"; }

// The "for everyone" difficulty (shared.h difficulty: 0..3 the ranks, 4 Mixed, 5 Scaling, 6 Demon, 7 Blind,
// 8 Tactician, 9 Mythic, 10 Noble, 11 Experimental) <-> a
// bot's tier
int roster_difficulty_tier(uint32_t d, int k) {
    return d < 4 ? (int)d : d == 5 ? HB_TIER_SCALING : d == 6 ? HB_TIER_DEMON : d == 7 ? HB_TIER_BLIND
         : d == 8 ? HB_TIER_TACTICIAN : d == 9 ? HB_TIER_MYTHIC : d == 10 ? HB_TIER_NOBLE
         : d == 11 ? HB_TIER_EXPERIMENTAL : roster_mixed_tier(k);
}
static uint32_t tier_difficulty(int tier) {
    return tier == HB_TIER_SCALING ? 5u : tier == HB_TIER_DEMON ? 6u : tier == HB_TIER_BLIND ? 7u : tier == HB_TIER_TACTICIAN ? 8u
         : tier == HB_TIER_MYTHIC ? 9u : tier == HB_TIER_NOBLE ? 10u
         : tier == HB_TIER_EXPERIMENTAL ? 11u : (uint32_t)tier;
}
// the difficulty pickers' buttons in rank order (Tactician between Heroic and Legendary, Blind, Mythic, then Demon
// after Legendary, then Noble, the testing difficulty: Nov 20), Mixed, Scaling last: its hover box is the last item's
// (Dec 3: Experimental after Noble)
#define DIFF_CHOICES 12
static const uint32_t DIFF_SHOWN[DIFF_CHOICES] = { 0, 1, 2, 8, 3, 7, 9, 6, 10, 11, 4, 5 };
static int difficulty_slot(uint32_t d) {
    for (int i = 0; i < DIFF_CHOICES; i++) if (DIFF_SHOWN[i] == d) return i;
    return 10;                                                // (Mixed)
}
const char* style_name(int s) { return s >= 0 && s < HB_STYLES ? STYLE_KEY[s] : "any"; }
int roster_max_teams(int title) { return hb_panel_firefight ? 1 : title == 1 ? 2 : HB_TEAMS_MAX; }   // (Firefight: yours)

static int key_index(const char* s, const char* const* keys, int n, int fallback) {
    for (int i = 0; i < n; i++)
        if (_stricmp(s, keys[i]) == 0) return i;
    return fallback;
}

bool roster_parse_line(const char* line, hb_roster& r) {
    unsigned v;
    if (sscanf_s(line, "roster=%u", &v) == 1) return true;
    if (sscanf_s(line, "teams=%u", &v) == 1) { r.teams = v < 2 ? 2 : v > HB_TEAMS_MAX ? HB_TEAMS_MAX : (int)v; return true; }
    if (strncmp(line, "bot=", 4) != 0) return false;
    if (r.n >= HB_ROSTER_MAX) return true;
    char buf[96]; strcpy_s(buf, line + 4);
    char* ctx = nullptr;
    char* team = strtok_s(buf, ",", &ctx);
    char* tier = strtok_s(nullptr, ",", &ctx);
    char* style = strtok_s(nullptr, ",", &ctx);
    char* name = ctx;                                         // the rest of the line (a name may hold commas)
    if (!team || !tier || !style || !name) return true;
    for (char* c = name; *c; c++) if (*c == '\r' || *c == '\n') *c = 0;
    if (!*name) return true;
    hb_bot& b = r.bot[r.n++];
    int t = atoi(team);
    b.team = (uint8_t)(t < 0 ? 0 : t >= HB_TEAMS_MAX ? HB_TEAMS_MAX - 1 : t);
    b.tier = (uint8_t)key_index(tier, TIER_KEY, HB_TIERS, 3);
    b.style = (uint8_t)key_index(style, STYLE_KEY, HB_STYLES, HB_STYLE_ANY);
    if (!hb_style_fits(b.tier, b.style)) b.style = HB_STYLE_ANY;   // (custom, Nov 14: no Demon Wheelman)
    strncpy_s(b.name, name, 15);
    if (b.team + 1 > r.teams) r.teams = b.team + 1;
    return true;
}

void roster_write(FILE* f, const hb_roster& r, const char* prefix) {
    fprintf(f, "%sroster=1\n", prefix);
    if (!*prefix) fprintf(f, "teams=%d\n", r.teams);
    for (int i = 0; i < r.n; i++)
        fprintf(f, "%sbot=%u,%s,%s,%s\n", prefix, r.bot[i].team, tier_key(r.bot[i].tier), style_name(r.bot[i].style), r.bot[i].name);
}

// ------------------------------------------------------------------ names (brain/names.py, same lists)
static const char* FIRST[] = { "Shadow", "Ghost", "Spartan", "Reaper", "Covert", "Silent", "Rogue", "Frost", "Iron", "Static", "Crimson",
    "Lone", "Rapid", "Hollow", "Grim", "Lucky", "Toxic", "Vapor", "Noble", "Echo", "Night", "Storm", "Pixel",
    "Nova", "Cosmic", "Lazy", "Salty", "Turbo", "Quiet", "Feral", "Dark", "Blood", "Lethal", "Insane", "Epic",
    "Mad", "Fatal", "Sick", "Legit", "Mythic", "Heroic", "Rampant", "Atomic", "Cyber", "Hyper", "Mega", "Ultra",
    "Phantom", "Spectre", "Brutal", "Savage", "Swift", "Zero", "Omega", "Alpha", "Delta", "Sierra", "Steel",
    "Chrome", "Venom", "Fury", "Havoc", "Rebel", "Outlaw", "Wicked", "Chief", "Major", "Agent", "Covie",
    "Plasma", "Sticky", "Frag", "Gravity", "Stealth", "Sneaky", "Bacon", "Elder", "Scarlet" };
static const char* SECOND[] = { "Wolf", "Sniper", "Hunter", "Falcon", "Viper", "Rider", "Blade", "Fox", "Owl", "Jackal", "Grunt", "Elite",
    "Brute", "Hawk", "Raven", "Tiger", "Panda", "Moose", "Badger", "Lynx", "Pilot", "Medic", "Ranger", "Bandit",
    "Nomad", "Drifter", "Warden", "Sentry", "Rocket", "Pistol", "Ninja", "Slayer", "Killa", "Gamer", "Assassin",
    "Dragon", "Demon", "Wraith", "Scorpion", "Mongoose", "Hornet", "Pelican", "Chopper", "Prowler", "Arbiter",
    "Prophet", "Marine", "Trooper", "Recon", "Scout", "Striker", "Gunner", "Sapper", "Warlord", "Legend", "Lord",
    "King", "Boss", "Beast", "Monkey", "Duck", "Taco", "Noob", "Fragger", "Camper", "Goat", "Bear", "Shark",
    "Cobra", "Skull", "Zealot", "Bomber", "Runner", "Carrier", "Sword", "Hammer", "Needler",
    "Magnum" };
static const char* WORDS[] = { "Plasmatic", "Overshield", "Needlerz", "Warthog", "Banshee", "Gulch", "Sidewinder", "Cortana", "Monitor",
    "Sentinel", "Flood", "Teabag", "Noscope", "Sticky", "Flagrunner", "Arbiter", "Pelican", "Scarab", "Mongoose",
    "Elephant", "Wraith", "Snipes", "Headshot", "Killtacular", "Overkill", "Killtrocity", "Killionaire",
    "Perfection", "Hogrider", "Rocketrider", "Swordlunge", "Doubleshot", "Quickscope", "Ragequit", "Partychat",
    "Gamerscore", "Redring", "Lagswitch", "Superjump", "Bridgecamp", "Lockout", "Guardian", "Valhalla",
    "Sandtrap", "Highground", "Zanzibar", "Ascension", "Headlong", "Chillout", "Midship", "Foundry", "Narrows",
    "Countdown", "Powerhouse", "Boardwalk", "Spartacus", "Grifball", "Juggernaut", "Oddball", "Bloodline",
    "Killjoy", "Pwnage", "Fragtastic", "Bubbleshield", "Spikegrenade" };
#define COUNT(a) (int)(sizeof(a) / sizeof((a)[0]))

static uint32_t rnd(uint32_t& s) { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s; }
static int rint(uint32_t& s, int n) { return (int)(rnd(s) % (uint32_t)n); }

static bool name_taken(const hb_roster& r, const char* n, int skip) {
    for (int i = 0; i < r.n; i++)
        if (i != skip && _stricmp(r.bot[i].name, n) == 0) return true;
    return false;
}

// this install's 15 bots (native\bin\bot_profiles.ini: brain/looks.py writes it on the first launch, the Settings
// tab's re-roll writes it again): new names come from them while any is free, so a bot keeps its name and look from
// match to match. Lines: experience=original|modern, effects=none|rare|common|frequent, bot=<name>,<seed>[,<clan tag>]
// A 4th field holds what the player set by hand in the bot editor: <game>.<field>=<value> pairs split by ';'
// (brain/looks.py overrides_of).
// (custom, Nov 11: PROF_MAX, was 32. The first 15 are this install's bots, the re-roll's; after them every other bot
// opened in the bot editor (Bot Matchmaking's pool, profile_ensure), kept by the re-roll)
enum { PROF_MAX = 1024, PROF_INSTALL = 15 };
static char g_prof[PROF_MAX][16];
static char g_prof_clan[PROF_MAX][6];
static uint32_t g_prof_seed[PROF_MAX];
static char g_prof_over[PROF_MAX][256];
static int g_nprof = 0;
static int g_experience = 0;                             // 0 Original, 1 Modern
static int g_effects = 0;                                // how many bots wear an armor effect: EFFECTS_LEVEL
static wchar_t g_prof_path[260];                         // the file bots_panel_profiles read, where a re-roll writes
static const char* EFFECTS_LEVEL[4] = { "none", "rare", "common", "frequent" };   // brain/looks.py EFFECT_CHANCE
static int g_species = 1;                                // the bots' species: 0 Spartans only, 1 mixed, 2 Elites only
static int g_elite_share = -1;                           // mixed: the percent rolled Elite (-1: each game's own mix)
static const char* SPECIES_LEVEL[3] = { "spartans", "mixed", "elites" };   // brain/looks.py elite_share

int profiles_count() { return g_nprof; }
const char* profile_name(int i) { return i >= 0 && i < g_nprof ? g_prof[i] : ""; }
const char* profile_clan(int i) { return i >= 0 && i < g_nprof ? g_prof_clan[i] : ""; }
int profiles_experience() { return g_experience; }
int profiles_effects() { return g_effects; }
int profiles_species() { return g_species; }
int profiles_elite_share() { return g_elite_share; }

static int effects_level(const char* v) {                // a level name; the first files said 0 (off) or 1 (on)
    for (int k = 0; k < 4; k++) if (_stricmp(v, EFFECTS_LEVEL[k]) == 0) return k;
    return atoi(v) != 0 ? 2 : 0;
}

void bots_panel_profiles(const wchar_t* path) {
    FILE* f = nullptr;
    if (path != g_prof_path) wcsncpy_s(g_prof_path, path, _TRUNCATE);
    g_nprof = 0;
    g_experience = 0;
    g_effects = 0;
    g_species = 1;
    g_elite_share = -1;
    if (_wfopen_s(&f, path, L"r") != 0 || !f) return;
    char line[512];
    while (g_nprof < PROF_MAX && fgets(line, sizeof line, f)) {
        for (char* c = line; *c; c++) if (*c == '\r' || *c == '\n') *c = 0;
        if (strncmp(line, "experience=", 11) == 0) { g_experience = _stricmp(line + 11, "modern") == 0; continue; }
        if (strncmp(line, "effects=", 8) == 0) { g_effects = effects_level(line + 8); continue; }
        if (strncmp(line, "species=", 8) == 0) {
            for (int k = 0; k < 3; k++) if (_stricmp(line + 8, SPECIES_LEVEL[k]) == 0) g_species = k;
            continue;
        }
        if (strncmp(line, "elites=", 7) == 0) { g_elite_share = atoi(line + 7) > 100 ? 100 : atoi(line + 7); continue; }
        if (strncmp(line, "bot=", 4) != 0) continue;
        char* name = line + 4;
        char* comma = strchr(name, ',');                     // <name>,<seed>[,<clan>[,<overrides>]]: no commas in names
        if (!comma || comma - name < 1 || comma - name > 15) continue;
        int k = g_nprof;
        memcpy(g_prof[k], name, comma - name);
        g_prof[k][comma - name] = 0;
        g_prof_seed[k] = (uint32_t)strtoul(comma + 1, nullptr, 10);
        g_prof_clan[k][0] = 0;
        g_prof_over[k][0] = 0;
        if (char* clan = strchr(comma + 1, ',')) {
            char* over = strchr(clan + 1, ',');
            size_t n = over ? (size_t)(over - clan - 1) : strlen(clan + 1);
            strncpy_s(g_prof_clan[k], clan + 1, n < 4 ? n : 4);
            if (over) strncpy_s(g_prof_over[k], over + 1, _TRUNCATE);
        }
        g_nprof++;
    }
    fclose(f);
}

const char* profile_clan_of(const char* name) {
    for (int i = 0; i < g_nprof; i++) if (_stricmp(g_prof[i], name) == 0) return g_prof_clan[i];
    return "";
}

int profile_index(const char* name) {
    for (int i = 0; i < g_nprof; i++) if (_stricmp(g_prof[i], name) == 0) return i;
    return -1;
}

// zlib's CRC-32 of the lower-case name, as brain/looks.py seed_of gives a bot that is not in the profiles its look seed
// (zlib.crc32(name.lower().encode("utf-8")) or 1)
uint32_t name_look_seed(const char* name) {
    uint32_t c = 0xFFFFFFFFu;
    for (const unsigned char* p = (const unsigned char*)name; *p; p++) {
        c ^= (uint32_t)tolower(*p);
        for (int k = 0; k < 8; k++) c = c & 1 ? (c >> 1) ^ 0xEDB88320u : c >> 1;
    }
    c ^= 0xFFFFFFFFu;
    return c ? c : 1;
}

bool profiles_save();
// (custom, Nov 11) any bot's profile, for the bot editor: one of the profiles, or a new one for a bot that has none (a
// pool bot) with the look seed and clan tag (none) the brain gives it already, so it looks the same; written now.
// -1: no room or no profiles file
int profile_ensure(const char* name) {
    int i = profile_index(name);
    if (i >= 0 || !name[0] || !g_prof_path[0] || g_nprof >= PROF_MAX) return i;
    i = g_nprof++;
    strncpy_s(g_prof[i], name, 15);
    g_prof_seed[i] = name_look_seed(name);
    g_prof_clan[i][0] = 0;
    g_prof_over[i][0] = 0;
    profiles_save();
    return i;
}

// the whole file again, as the panel holds it (the editor's changes); false if it could not be written
bool profiles_save() {
    FILE* f = nullptr;
    if (!g_prof_path[0] || _wfopen_s(&f, g_prof_path, L"w") != 0 || !f) return false;
    fprintf(f, "; this install's bots (the Settings tab, brain/looks.py): name, look seed, clan tag, looks set by hand\n");
    fprintf(f, "experience=%s\neffects=%s\n", g_experience ? "modern" : "original", EFFECTS_LEVEL[g_effects & 3]);
    fprintf(f, "species=%s\n", SPECIES_LEVEL[g_species >= 0 && g_species < 3 ? g_species : 1]);
    if (g_elite_share >= 0) fprintf(f, "elites=%d\n", g_elite_share);
    for (int i = 0; i < g_nprof; i++) {
        if (g_prof_over[i][0]) fprintf(f, "bot=%s,%u,%s,%s\n", g_prof[i], g_prof_seed[i], g_prof_clan[i], g_prof_over[i]);
        else fprintf(f, "bot=%s,%u,%s\n", g_prof[i], g_prof_seed[i], g_prof_clan[i]);
    }
    fclose(f);
    return true;
}

// one hand-set look value ("h3.primary"), or -1
int profile_over_get(int i, const char* key) {
    if (i < 0 || i >= g_nprof) return -1;
    size_t kl = strlen(key);
    for (const char* p = g_prof_over[i]; *p;) {
        const char* end = strchr(p, ';');
        if (!strncmp(p, key, kl) && p[kl] == '=') return atoi(p + kl + 1);
        if (!end) break;
        p = end + 1;
    }
    return -1;
}

// set (v >= 0) or clear (v < 0) one hand-set look value; every other pair kept in its order
void profile_over_set(int i, const char* key, int v) {
    if (i < 0 || i >= g_nprof) return;
    char out[256] = "";
    size_t kl = strlen(key);
    const char* p = g_prof_over[i];
    while (*p) {
        const char* end = strchr(p, ';');
        size_t n = end ? (size_t)(end - p) : strlen(p);
        if (n && !(n > kl && !strncmp(p, key, kl) && p[kl] == '=')) {
            if (out[0]) strcat_s(out, ";");
            strncat_s(out, p, n);
        }
        if (!end) break;
        p = end + 1;
    }
    if (v >= 0) {
        char kv[48]; sprintf_s(kv, "%s=%d", key, v);
        if (strlen(out) + strlen(kv) + 2 < sizeof out) { if (out[0]) strcat_s(out, ";"); strcat_s(out, kv); }
    }
    strcpy_s(g_prof_over[i], out);
}

// ------------------------------------------------------------------ the profile view's data each bot's look as
// rolled (native/bin/bot_looks.ini, brain/looks.py export_view, written by tools/looks_export.py): the view shows the
// result of the roll, never "Random". Lines: <name>|<game>|own|other|k=v... ("own": its preferred species, "other":
// the other)
struct look_line { char name[16]; char game[6]; bool other; char kv[640]; };   // (Reach / Halo 4 piece lists: ~500)
static std::vector<look_line> g_look;                    // (custom, Nov 11: was 192 lines, the 15 bots' worth)
static int g_nlook = 0;
static ULONGLONG g_look_mtime = 0, g_look_check = 0, g_look_asked = 0;
static unsigned long long (*g_make_texture)(int w, int h, const unsigned char* rgba) = nullptr;   // bots_panel_env

static ULONGLONG file_mtime(const wchar_t* p) {
    WIN32_FILE_ATTRIBUTE_DATA a;
    if (!GetFileAttributesExW(p, GetFileExInfoStandard, &a)) return 0;
    return (ULONGLONG)a.ftLastWriteTime.dwHighDateTime << 32 | a.ftLastWriteTime.dwLowDateTime;
}
// a file beside bot_profiles.ini (native\bin\...)
static void bin_file(wchar_t* out, size_t cap, const wchar_t* name) {
    wcsncpy_s(out, cap, g_prof_path, _TRUNCATE);
    wchar_t* s = wcsrchr(out, L'\\');
    if (s) s[1] = 0; else out[0] = 0;
    wcscat_s(out, cap, name);
}
// runs tools/looks_export.py for these profiles, in the background (the preview waits for it). The tools folder: two up
// from native\bin in an install; the preview's profiles live in temp, so there the preview exe's own repo
static void looks_refresh(bool wait) {
    if (!g_prof_path[0]) return;
    wchar_t root[260], view[260], cmd[1024];
    bin_file(root, 260, L"");
    bin_file(view, 260, L"bot_looks.ini");
    wchar_t* s = wcsstr(root, L"\\native\\bin\\");
    if (!s) {
        GetModuleFileNameW(nullptr, root, 260);
        s = wcsstr(root, L"\\native\\bin\\");
        if (!s) return;
    }
    *s = 0;
    wchar_t py[MAX_PATH + 2]; hb_python(root, py, MAX_PATH + 2);
    swprintf_s(cmd, L"%s -I \"%s\\tools\\looks_export.py\" \"%s\" \"%s\"", py, root, g_prof_path, view);
    STARTUPINFOW si{}; si.cb = sizeof si;
    PROCESS_INFORMATION pi{};
    if (CreateProcessW(nullptr, cmd, nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi)) {
        if (wait) WaitForSingleObject(pi.hProcess, 15000);
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }
    g_look_asked = GetTickCount64();
}
// re-reads bot_looks.ini when it changed (twice a second at most; every frame for 3 s after asking for one, so a pick
// shows on the bot in the export's 0.35 s, not up to 0.85); asks for a fresh one when it is older than the profiles
// (made before an edit or a re-roll) or missing
static void looks_load() {
    ULONGLONG now = GetTickCount64();
    if (now - g_look_check < 500 && now - g_look_asked > 3000) return;
    g_look_check = now;
    wchar_t view[260];
    bin_file(view, 260, L"bot_looks.ini");
    ULONGLONG mt = file_mtime(view), pt = file_mtime(g_prof_path);
    if ((mt == 0 || mt < pt) && now - g_look_asked > 5000) looks_refresh(false);
    if (mt == 0 || mt == g_look_mtime) return;
    g_look_mtime = mt;
    FILE* f = nullptr;
    if (_wfopen_s(&f, view, L"r") != 0 || !f) return;
    g_look.clear();
    g_nlook = 0;
    char line[800];
    while (fgets(line, sizeof line, f)) {
        if (line[0] == ';') continue;
        for (char* c = line; *c; c++) if (*c == '\r' || *c == '\n') *c = 0;
        char* a = strchr(line, '|'); if (!a) continue; *a++ = 0;
        char* b = strchr(a, '|'); if (!b) continue; *b++ = 0;
        char* c = strchr(b, '|'); if (!c) continue; *c++ = 0;
        g_look.emplace_back();
        look_line& L = g_look.back();
        strncpy_s(L.name, line, _TRUNCATE);
        strncpy_s(L.game, a, _TRUNCATE);
        L.other = strcmp(b, "other") == 0;
        strncpy_s(L.kv, c, _TRUNCATE);
        g_nlook++;
    }
    fclose(f);
}
// where a field's value starts in a bot's rolled look in a game (own or the other species), nullptr when not known
static const char* look_field(const char* name, const char* game, bool other, const char* field) {
    size_t fl = strlen(field);
    for (int i = 0; i < g_nlook; i++) {
        const look_line& L = g_look[i];
        if (L.other != other || strcmp(L.game, game) || _stricmp(L.name, name)) continue;
        for (const char* p = L.kv; *p;) {
            if (!strncmp(p, field, fl) && p[fl] == '=') return p + fl + 1;
            const char* e = strchr(p, ';');
            if (!e) break;
            p = e + 1;
        }
        return nullptr;
    }
    return nullptr;
}
// a field of a bot's rolled look in a game (own or the other species), -1 when not known
static int look_get(const char* name, const char* game, bool other, const char* field) {
    const char* v = look_field(name, game, other, field);
    return v ? atoi(v) : -1;
}
// a text field (Reach's "pieces": region:permutation,...), "" when not known
static int g_snd_frame = -10, g_snd_quiet = 0;          // (panel_sounds; also tells the panel just opened)
// Scaling difficulty's hover box (brain/scaling.py write_view: logs\scaling_view.txt, a block of numbers for each
// "games averaged" choice; tools/scaling_view.py brings it up to date, run as the panel opens)
static wchar_t g_scale_file[260];
static char g_scale_text[32768];
static ULONGLONG g_scale_mt, g_scale_check;
void hb_python(const wchar_t* root, wchar_t* out, size_t cap) {
    wchar_t exe[MAX_PATH];
    swprintf_s(exe, L"%s\\python\\python.exe", root);
    if (GetFileAttributesW(exe) != INVALID_FILE_ATTRIBUTES) swprintf_s(out, cap, L"\"%s\"", exe);
    else swprintf_s(out, cap, L"python");
}
static bool repo_root(wchar_t* root, size_t cap) {         // the repo: two up from native\bin (the preview: its exe's)
    bin_file(root, cap, L"");
    wchar_t* s = wcsstr(root, L"\\native\\bin\\");
    if (!s) {
        GetModuleFileNameW(nullptr, root, (DWORD)cap);
        s = wcsstr(root, L"\\native\\bin\\");
        if (!s) return false;
    }
    *s = 0;
    return true;
}
static void scale_refresh() {
    wchar_t root[260], cmd[1024];
    if (!repo_root(root, 260)) return;
    wchar_t sp[260]; bin_file(sp, 260, L"scaling.ini");     // (the Advanced tab's; the preview's in temp)
    wchar_t py[MAX_PATH + 2]; hb_python(root, py, MAX_PATH + 2);
    swprintf_s(cmd, L"%s -I \"%s\\tools\\scaling_view.py\" \"%s\\native\\bin\\botcore.ini\" \"%s\"", py, root, root, sp);
    STARTUPINFOW si{}; si.cb = sizeof si;
    PROCESS_INFORMATION pi{};
    if (CreateProcessW(nullptr, cmd, nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi)) {
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }
}
static void scale_load() {                                 // re-read when the file changed, twice a second at most
    ULONGLONG now = GetTickCount64();
    if (now - g_scale_check < 500) return;
    g_scale_check = now;
    if (!g_scale_file[0]) {
        wchar_t root[260];
        if (!repo_root(root, 260)) return;
        swprintf_s(g_scale_file, L"%s\\logs\\scaling_view.txt", root);
    }
    ULONGLONG mt = file_mtime(g_scale_file);
    if (!mt || mt == g_scale_mt) return;
    FILE* f = nullptr;
    if (_wfopen_s(&f, g_scale_file, L"rb") != 0 || !f) return;
    size_t n = fread(g_scale_text, 1, sizeof g_scale_text - 1, f);
    fclose(f);
    g_scale_text[n] = 0;
    g_scale_mt = mt;
}
static void look_text(const char* name, const char* game, bool other, const char* field, char* out, size_t cap) {
    const char* v = look_field(name, game, other, field);
    size_t n = v ? strcspn(v, ";") : 0;
    if (n >= cap) n = cap - 1;
    memcpy(out, v ? v : "", n);
    out[n] = 0;
}
// the species a bot rolled in a game, before any hand-set one (Halo 2 / Reach "species", Halo 3 "model")
static int rolled_species(int game_index);

// pictures: native\bin\<file>.rgba (uint32 width, height, then RGBA), made a texture once
struct tex_entry { char key[64]; ImTextureID id; int w, h; };
static tex_entry g_tex[256];                             // (custom, Nov 11: was 64; the lobby's emblems too)
static int g_ntex = 0;
static const tex_entry* texture(const char* key, const wchar_t* file) {
    for (int i = 0; i < g_ntex; i++) if (!strcmp(g_tex[i].key, key)) return g_tex[i].id ? &g_tex[i] : nullptr;
    if (g_ntex >= COUNT(g_tex)) return nullptr;
    tex_entry& t = g_tex[g_ntex++];                          // tried once: a missing file is not looked for every frame
    strncpy_s(t.key, key, _TRUNCATE);
    t.id = ImTextureID_Invalid; t.w = t.h = 0;
    wchar_t path[300];
    bin_file(path, 300, file);
    FILE* f = nullptr;
    if (_wfopen_s(&f, path, L"rb") != 0 || !f) {             // beside the program (the preview: its profiles are in temp)
        GetModuleFileNameW(nullptr, path, 300);
        if (wchar_t* sl = wcsrchr(path, L'\\')) sl[1] = 0;
        wcscat_s(path, file);
        if (_wfopen_s(&f, path, L"rb") != 0) f = nullptr;
    }
    if (!g_make_texture || !f) { if (f) fclose(f); return nullptr; }
    uint32_t wh[2] = { 0, 0 };
    if (fread(wh, 4, 2, f) == 2 && wh[0] && wh[1] && wh[0] <= 4096 && wh[1] <= 4096) {
        size_t n = (size_t)wh[0] * wh[1] * 4;
        unsigned char* px_ = (unsigned char*)malloc(n);
        if (px_ && fread(px_, 1, n, f) == n) { t.id = g_make_texture((int)wh[0], (int)wh[1], px_); t.w = wh[0]; t.h = wh[1]; }
        free(px_);
    }
    fclose(f);
    return t.id ? &t : nullptr;
}
// a picture taken again (native/bin/looks: a new look): drop the cached one so the next frame loads it
static void texture_forget(const char* prefix) {
    for (int i = 0; i < g_ntex; i++)
        if (!strncmp(g_tex[i].key, prefix, strlen(prefix))) { g_tex[i] = g_tex[--g_ntex]; i--; }
}

// a made-up gamertag (brain/names.py styles): first + second word, a word and a number, xXwordXx, a Halo word
static void made_name(char* n, size_t cap, uint32_t& s) {
    int style = rint(s, 100);
    if (style < 35) sprintf_s(n, cap, "%s%s", FIRST[rint(s, COUNT(FIRST))], SECOND[rint(s, COUNT(SECOND))]);
    else if (style < 60) {
        const int pick[5] = { 1 + rint(s, 99), 100 + rint(s, 900), 7, 117, 343 };
        int k = rint(s, COUNT(FIRST) + COUNT(SECOND));
        sprintf_s(n, cap, "%s%d", k < COUNT(FIRST) ? FIRST[k] : SECOND[k - COUNT(FIRST)], pick[rint(s, 5)]);
    } else if (style < 75) {
        int k = rint(s, COUNT(SECOND) + COUNT(WORDS));
        sprintf_s(n, cap, "xX%.9sXx", k < COUNT(SECOND) ? SECOND[k] : WORDS[k - COUNT(SECOND)]);
    } else if (style < 90) {
        static const char* SUF[6] = { "", "", "x", "TV", "HD", "_" };
        const char* suf = SUF[rint(s, 6)];
        if (suf[0] == '_') sprintf_s(n, cap, "%s_%d", WORDS[rint(s, COUNT(WORDS))], 1 + rint(s, 9));
        else sprintf_s(n, cap, "%s%s", WORDS[rint(s, COUNT(WORDS))], suf);
    } else {
        static const char* PRE[5] = { "The", "Mr", "Lil", "Big", "Sir" };
        sprintf_s(n, cap, "%s%s", PRE[rint(s, 5)], SECOND[rint(s, COUNT(SECOND))]);
    }
    n[15] = 0;
}

// clan tags, Halo and Xbox 360 era (4 characters at most): brain/looks.py CLAN_TAGS, the same list in the same order
static const char* CLAN_TAGS[] = {
    "ODST", "TBK", "EVO", "NV", "GG", "HAVK", "SPRT", "R3D", "UNSC", "OGs", "FFA", "PRO", "MLG", "ELTE", "GRNT",
    "SKL", "X7", "VX", "117", "BRT", "ONI", "NOBL", "SIX", "MJLR", "CORT", "ARBY", "JKAL", "HNTR", "FLOD", "SNTL",
    "BNSH", "WRTH", "HOG", "GHST", "PELI", "SCRB", "SPNK", "MNGS", "HORN", "ELPH", "MNTR", "343", "BNGE", "HCS", "RROD",
    "XBL", "LIVE", "GOLD", "360", "LAN", "SPLT", "BNET", "GS", "ACHV", "PWND", "N00B", "LAG", "TBAG", "NADE", "STKY",
    "SNPR", "SWAT", "CTF", "KOTH", "ODDB", "JUGG", "INFX", "VIP", "BTB", "REKT", "FRAG", "SWRD", "BR55", "DMR", "MA5",
    "M6D", "NDLR", "CARB", "EMP", "OVR", "CAMO", "BUBL", "LZR", "RKT", "SPKR", "PPST", "FUEL", "GRAV", "HLJM", "S3",
    "SPII", "POA", "INF", "NMPD", "BUCK", "DTCH", "RMEO", "ROOK", "MCKY", "SGT", "JHNS", "KAT", "EMIL", "JUN", "JRGE",
    "CRTR", "KEYS", "RTAS", "SANG", "KIG", "YANM", "COVN", "BRUT", "GRNY", "PROP", "FORR", "HALO", "ARK", "REQ", "BGLC",
    "LCKT", "GRDN", "PIT", "NRWS", "VLHL", "SNWB", "HMRG", "ZBAR", "IVRY", "MDTR", "LSTN", "HGND", "CNST", "SWMP", "OBRN",
    "WARL", "AFTR", "SWRM", "TOP", "ACE", "KOS", "DOA", "AIM", "HDSH", "NSCP", "QSCP", "WAVE", "DUAL", "BXR", "DBLK",
    "TRPL", "OVKL", "KLTX", "KLPC", "RAMP", "LEGD", "HERO", "RECN", "EOD", "CQB", "EVA", "SCUT", "MKV", "MKVI", "HYBS",
    "KTNA", "RGUE", "SCTY", "JFO", "GUNG", "PLSM", "SHDE", "WRTN", "PWN", "SKLZ", "LGND", "MYTH", "IRON", "KILL", "BOOM",
    "PEW", "LOL", "OMG", "LEET", "1337", "H4X", "UBER", "EPIC", "FAIL", "BRB", "AFK", "OP", "DLC", "RVB", "CHF",
    "ARB", "SPRK", "GLTY", "MJ", "BLUE", "RED", "ASLT", "TERR", "HDHT", "GRFB", "RICO", "DOMN", "SPAR", "FIRE", "ICE",
    "VOID", "APEX", "ZERO", "NOVA", "OMEN", "WOLF", "VPR", "HAWK", "RAVN", "GRIM", "REAP", "SHDW", "STLH", "RAID", "WAR",
    "SOS", "TEAM", "CLAN", "SQD", "ARMY", "NAVY", "MRNE", "HELO", "PLT", "RKTS", "SNPZ", "NDLZ", "BRS", "DMRS", "ARS",
    "SMG", "SPEC", "SPTN", "IV", "III", "II", "REB", "OUT", "XB1", "XBX", "PAD", "SKRT", "TKO", "KO", "HAX",
    "MOD", "GLHF", "GGWP", "EZ", "NOPE", "YOLO", "SWAG", "BRUH", "MLG4", "PROZ", "OGZ", "KNG", "QUEN", "ROYL", "DYN",
    "VNGD", "AXIS", "ALFA", "BRVO", "CHRL", "ECHO", "FXTR", "GOLF", "HTL", "INDA", "JLT", "KILO", "LIMA", "MIKE", "OSCR",
    "PAPA", "QBC", "ROMO", "SRRA", "TNGO", "UNI", "VCTR", "WSKY", "XRAY", "YNKE", "ZULU", "ODS", "SPRC", "CRTX", "FRGE",
    "THTR", "FILM", "SHOT", "CLIP", "MNTG", "TBG", "NADZ", "PLZ", "SRSL", "COOP", "LGDY", "SKUL", "IWHB", "GRUN", "TILT",
    "MYTC", "CTCH", "FAMN", "TOUG", "BLND", "BLCK", "COWB", "BLPF",
};

// a clan tag: a known tag 2 times in 3, else 2-4 capitals and digits, the way real tags look (X7, GG4)
static void made_clan(char* t, uint32_t& s) {
    if (rint(s, 3) < 2) { strcpy_s(t, 6, CLAN_TAGS[rint(s, COUNT(CLAN_TAGS))]); return; }
    static const char AZ[] = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789";
    int n = 2 + rint(s, 3);
    for (int i = 0; i < n; i++) t[i] = AZ[rint(s, (int)sizeof AZ - 1)];
    t[n] = 0;
}

bool profiles_reroll(const wchar_t* path, int experience, int effects, uint32_t seed, int species, int elite_share) {
    uint32_t s = seed | 1;
    char names[15][16];
    for (int i = 0; i < 15; i++) {
        for (int tries = 0; tries < 200; tries++) {
            made_name(names[i], sizeof names[i], s);
            bool dup = false;
            for (int k = 0; k < i; k++) dup |= _stricmp(names[k], names[i]) == 0;
            if (!dup) break;
        }
    }
    // clans as friends play: two or three tags, each shared by a few of the 15; about half the bots in none
    char clans[3][6];
    int nclans = 2 + rint(s, 2);
    for (int c = 0; c < nclans; c++) made_clan(clans[c], s);
    FILE* f = nullptr;
    if (_wfopen_s(&f, path, L"w") != 0 || !f) return false;
    fprintf(f, "; this install's bots (the Settings tab's re-roll, brain/looks.py): name, look seed, clan tag\n");
    fprintf(f, "experience=%s\neffects=%s\n", experience ? "modern" : "original", EFFECTS_LEVEL[effects >= 0 && effects < 4 ? effects : 0]);
    fprintf(f, "species=%s\n", SPECIES_LEVEL[species >= 0 && species < 3 ? species : 1]);
    if (species == 1 && elite_share >= 0) fprintf(f, "elites=%d\n", elite_share > 100 ? 100 : elite_share);
    for (int i = 0; i < 15; i++) {
        uint32_t look = rnd(s) & 0x7FFFFFFF;
        const char* clan = rint(s, 100) < 55 ? clans[rint(s, nclans)] : "";
        fprintf(f, "bot=%s,%u,%s\n", names[i], look ? look : 1, clan);
    }
    // (custom, Nov 11) the bots edited beyond the install's 15 (Bot Matchmaking's pool, profile_ensure) are kept as
    // they were: a re-roll draws the 15 again, never the bots the player dressed (a new name taking one's place: theirs)
    for (int k = PROF_INSTALL; k < g_nprof; k++) {
        bool clash = false;
        for (int i = 0; i < 15; i++) clash |= _stricmp(names[i], g_prof[k]) == 0;
        if (clash) continue;
        if (g_prof_over[k][0]) fprintf(f, "bot=%s,%u,%s,%s\n", g_prof[k], g_prof_seed[k], g_prof_clan[k], g_prof_over[k]);
        else fprintf(f, "bot=%s,%u,%s\n", g_prof[k], g_prof_seed[k], g_prof_clan[k]);
    }
    fclose(f);
    bots_panel_profiles(path);
    return true;
}

// ------------------------------------------------------------------ Bot Matchmaking (custom, Nov 10; bots_panel.h)
// The owner: "I have a call of duty mod with bots that can switch between 1-1000 bots per match due to a name que
// file"; "every bot to be able to be customized and saved". The game holds 16 players, so the pool is any size and
// each match seats up to 15 of it, the next names down the file. bot_pool.txt lines: a name (cut to 15 characters,
// the game's name field; printable ASCII, no commas; a repeat kept, never seated twice at once); # or ; starts a comment
// line.
// bot_pool_saved.ini lines: next=<queue position>, saved=<tier key>,<style key>,<name>.
uint32_t hb_matchmaking = 1;
uint32_t hb_pool_format = 4;                             // (custom, Nov 16) 4: bot_pool_4v4.txt, 8: bot_pool_8v8.txt
static const int POOL_SEED_N = 60;                       // a new pool: the 15 profiles first, then made-up names
struct pool_saved { char name[16]; uint8_t tier, style; };
static std::vector<std::string> g_pool;
static std::vector<pool_saved> g_pool_saved;
static int g_pool_next = 0;
static int g_pool_next_fmt[2];                           // (Nov 16) each format's queue position (4v4, 8v8)
static uint32_t g_pool_salt = 0;                         // (Nov 16) "Reshuffle clans": a new spread of the parties
static int pool_fmt_ix() { return hb_pool_format >= 8 ? 1 : 0; }
static wchar_t g_pool_dir[260];
static int g_humans[HB_TEAMS_MAX];                       // (Nov 13) the people by team, for the team points
// (Nov 23) the player's own rating and their team in the last lobby bot_pool_matchmake dealt (-1: none since the pool
// was loaded: every person 1600); the friends who joined, each with their own rating, on the teams it gave them
static int g_me_points = SR_PERSON_START, g_me_points_team = -1;
static int g_friend_rating[HB_ROSTER_MAX], g_friend_team[HB_ROSTER_MAX], g_nfriends;

static bool pool_clean(const char* in, char out[16]) {
    while (*in == ' ' || *in == '\t') in++;
    int n = 0;
    for (const char* c = in; *c && *c != '\r' && *c != '\n' && n < 15; c++) {
        unsigned char u = (unsigned char)*c;
        if (u < 0x20 || u > 0x7E || u == ',') continue;   // (a UTF-8 BOM, tabs, commas: dropped)
        out[n++] = (char)u;
    }
    while (n && out[n - 1] == ' ') n--;
    out[n] = 0;
    return n > 0;
}

// (custom, Nov 13, the owner: "bots names with *5 ... pop up multiple times but be the same profile") a pool line's name
// and its turns: "Name*5" is one bot, the same profile and player card, coming up 5 times in the queue (1-99); any other
// line is 1 turn, a repeated line still one more
static bool pool_line(const char* in, char out[16], int* turns) {
    char buf[512];
    strncpy_s(buf, in, _TRUNCATE);
    size_t n = strlen(buf);
    while (n && (buf[n - 1] == '\r' || buf[n - 1] == '\n' || buf[n - 1] == ' ' || buf[n - 1] == '\t')) buf[--n] = 0;
    int w = 1;
    char* star = strrchr(buf, '*');
    if (star && star[1] && strlen(star + 1) <= 3 && strspn(star + 1, "0123456789") == strlen(star + 1)) {
        w = atoi(star + 1);
        w = w < 1 ? 1 : w > 99 ? 99 : w;
        *star = 0;
    }
    if (turns) *turns = w;
    return pool_clean(buf, out);
}

static std::string pool_key(const char* name) {
    std::string k(name);
    for (char& c : k) c = (char)tolower((unsigned char)c);
    return k;
}

static void pool_write_new(const wchar_t* path) {
    FILE* f = nullptr;
    if (_wfopen_s(&f, path, L"w") != 0 || !f) return;
    fprintf(f, "# Bot Matchmaking's pool (BOTS panel > Settings): one bot name per line, in queue order.\n"
               "# Add as many as you like, any time; each match's seats take the next names down the list.\n"
               "# Names over 15 characters are cut to 15, lines starting # or ; are notes. A name listed more than once\n"
               "# comes up more often (never in two seats at once); Name*5 on one line: that bot 5 times, spread out.\n");
    std::unordered_set<std::string> seen;
    int n = 0;
    for (int k = 0; k < g_nprof && n < POOL_SEED_N; k++)
        if (seen.insert(pool_key(g_prof[k])).second) { fprintf(f, "%s\n", g_prof[k]); n++; }
    uint32_t s = 0x5EED0060u;
    char name[64];
    for (int tries = 0; n < POOL_SEED_N && tries < 5000; tries++) {
        made_name(name, sizeof name, s);
        if (seen.insert(pool_key(name)).second) { fprintf(f, "%s\n", name); n++; }
    }
    fclose(f);
}

// ---- (custom, Nov 16) the 4v4 and 8v8 files. The owner: "a bot text file formatted for 4v4 or 8v8", "clan parties to
// be up to 4 or up to 8", "Distance clans in the text file, but add variety so teams can play". bot_pool.txt stays the
// file the owner edits; bot_pool_4v4.txt / bot_pool_8v8.txt are made from it (again whenever it, a bot's clan tag or the
// reshuffle changes: their "# source=" line): the lines of bots in no clan (or a clan of one) in their own order, notes
// with them; each clan's lines in rounds (a round: each of its bots' next line, as Group parties did), cut into parties
// of up to 4 / 8; the clans' parties taken round by round in a shuffled clan order (one clan's parties apart), about 1 in
// 4 with the next party of another clan beside it (the two clans meet), and the parties spread evenly through the file
static uint32_t pool_mix(uint32_t h, uint32_t v) { return (h ^ v) * 16777619u; }

static bool pool_note(const char* c) {
    while (*c == ' ' || *c == '\t') c++;
    return *c == '#' || *c == ';';
}

static bool pool_blank(const char* c) {
    while (*c == ' ' || *c == '\t' || *c == '\r' || *c == '\n') c++;
    return !*c;
}

// the file's lines (no line ends) and their hash, with the clans and the reshuffle mixed in; false: no file
static bool pool_master(const wchar_t* p, std::vector<std::string>& lines, uint32_t& sig) {
    lines.clear();
    sig = 2166136261u;
    FILE* f = nullptr;
    if (_wfopen_s(&f, p, L"rb") != 0 || !f) return false;
    char line[512];
    while (fgets(line, sizeof line, f)) {
        size_t n = strlen(line);
        while (n && (line[n - 1] == '\r' || line[n - 1] == '\n')) line[--n] = 0;
        lines.push_back(line);
        for (const char* c = line; *c; c++) sig = pool_mix(sig, (uint8_t)*c);
        sig = pool_mix(sig, '\n');
    }
    fclose(f);
    for (int k = 0; k < g_nprof; k++) {
        for (const char* c = g_prof[k]; *c; c++) sig = pool_mix(sig, (uint8_t)tolower((unsigned char)*c));
        sig = pool_mix(sig, ',');
        for (const char* c = g_prof_clan[k]; *c; c++) sig = pool_mix(sig, (uint8_t)tolower((unsigned char)*c));
        sig = pool_mix(sig, ';');
    }
    sig = pool_mix(sig, g_pool_salt);
    return true;
}

// one format's file from bot_pool.txt's lines: the clans with 2+ bots in it, -1 not written
static int pool_write_format(const std::vector<std::string>& lines, int party, uint32_t sig, const wchar_t* out) {
    // the clans with two or more bots in the file (one alone is no party: a line like any other)
    std::unordered_map<std::string, std::unordered_set<std::string>> bots_of;
    std::vector<std::string> clan_of(lines.size()), key_of(lines.size());
    char name[16];
    for (size_t i = 0; i < lines.size(); i++) {
        if (pool_note(lines[i].c_str()) || pool_blank(lines[i].c_str())) continue;
        const char* c = lines[i].c_str();
        while (*c == ' ' || *c == '\t') c++;
        if (!pool_line(c, name, nullptr)) continue;
        const char* cl = profile_clan_of(name);
        if (!cl[0]) continue;
        clan_of[i] = pool_key(cl);
        key_of[i] = pool_key(name);
        bots_of[clan_of[i]].insert(key_of[i]);
    }
    size_t start = 0;                                    // (the file's own opening notes: ours instead)
    while (start < lines.size() && (pool_note(lines[start].c_str()) || pool_blank(lines[start].c_str()))) start++;
    std::vector<int> solo;                               // line indexes, in order
    std::vector<std::string> clans;                      // first-seen order
    std::unordered_map<std::string, std::vector<std::string>> members;      // a clan's bots, first-seen order
    std::unordered_map<std::string, std::vector<int>> lines_of;             // a bot's lines
    for (size_t i = start; i < lines.size(); i++) {
        if (pool_blank(lines[i].c_str())) continue;
        if (clan_of[i].empty() || bots_of[clan_of[i]].size() < 2) { solo.push_back((int)i); continue; }
        std::vector<std::string>& m = members[clan_of[i]];
        if (m.empty()) clans.push_back(clan_of[i]);
        if (!lines_of.count(key_of[i])) m.push_back(key_of[i]);
        lines_of[key_of[i]].push_back((int)i);
    }
    // each clan's parties: round by round, each round cut to the party size
    struct pparty { std::vector<int> line; int clan; };
    std::vector<std::vector<pparty>> per(clans.size());
    for (size_t c = 0; c < clans.size(); c++)
        for (size_t round = 0;; round++) {
            std::vector<int> g;
            for (const std::string& b : members[clans[c]]) if (round < lines_of[b].size()) g.push_back(lines_of[b][round]);
            if (g.empty()) break;
            for (size_t k = 0; k < g.size(); k += (size_t)party) {
                pparty pp; pp.clan = (int)c;
                for (size_t j = k; j < g.size() && j < k + (size_t)party; j++) pp.line.push_back(g[j]);
                per[c].push_back(pp);
            }
        }
    // the order: a round of every clan's next party, the clans shuffled each round
    uint32_t rng = sig | 1;
    std::vector<pparty> order;
    std::vector<size_t> next(clans.size(), 0);
    for (;;) {
        std::vector<int> left;
        for (size_t c = 0; c < clans.size(); c++) if (next[c] < per[c].size()) left.push_back((int)c);
        if (left.empty()) break;
        for (int j = (int)left.size() - 1; j > 0; j--) std::swap(left[j], left[rint(rng, j + 1)]);
        for (int c : left) order.push_back(per[c][next[c]++]);
    }
    // the places: one or two parties (two clans meeting, about 1 in 4) each, spread evenly through the other lines
    std::vector<std::vector<int>> slot;
    for (size_t k = 0; k < order.size(); k++) {
        std::vector<int> s = order[k].line;
        if (k + 1 < order.size() && order[k + 1].clan != order[k].clan && rint(rng, 100) < 25) {
            s.insert(s.end(), order[k + 1].line.begin(), order[k + 1].line.end());
            k++;
        }
        slot.push_back(s);
    }
    int ns = (int)slot.size(), nsolo = (int)solo.size();
    std::vector<int> at(ns, 0);
    double gap = ns ? (double)nsolo / ns : 0.0;
    for (int k = 0; k < ns; k++) {
        int a = (int)(k * gap + gap * (0.25 + 0.5 * rint(rng, 1000) / 1000.0));
        at[k] = a < 0 ? 0 : a > nsolo ? nsolo : a;
    }
    FILE* f = nullptr;
    if (_wfopen_s(&f, out, L"wb") != 0 || !f) return -1;
    fprintf(f, "# Made by Bot Matchmaking from bot_pool.txt for %dv%d lobbies: each clan's bots together in parties of up to\n"
               "# %d, the parties spread out (some beside another clan's, so the clans meet). Edit bot_pool.txt, not this file:\n"
               "# this one is made again whenever bot_pool.txt or a bot's clan tag changes.\n"
               "# source=%08x\n", party, party, party, sig);
    for (int i = 0, k = 0; i <= nsolo; i++) {
        for (; k < ns && at[k] <= i; k++)
            for (int l : slot[k]) fprintf(f, "%s\n", lines[l].c_str());
        if (i < nsolo) fprintf(f, "%s\n", lines[solo[i]].c_str());
    }
    fclose(f);
    return (int)clans.size();
}

static void pool_format_path(wchar_t* out, size_t cap, int ix) {
    swprintf_s(out, cap, L"%sbot_pool_%s.txt", g_pool_dir, ix ? L"8v8" : L"4v4");
}

// that format's file made again when bot_pool.txt (or a clan tag, or the reshuffle) changed since, or always (force):
// the clans, -1 not written, -2 nothing to do
static int pool_ensure_format(int ix, bool force) {
    wchar_t p[300], out[300];
    swprintf_s(p, L"%sbot_pool.txt", g_pool_dir);
    pool_format_path(out, 300, ix);
    std::vector<std::string> lines;
    uint32_t sig;
    if (!pool_master(p, lines, sig)) return -1;
    sig = pool_mix(sig, ix ? 8u : 4u);
    if (!force) {
        FILE* f = nullptr;
        uint32_t had = 0;
        bool found = false;
        if (_wfopen_s(&f, out, L"rb") == 0 && f) {
            char line[512];
            for (int k = 0; k < 8 && fgets(line, sizeof line, f); k++)
                if (sscanf_s(line, "# source=%x", &had) == 1) { found = true; break; }
            fclose(f);
        }
        if (found && had == sig) return -2;
    }
    return pool_write_format(lines, ix ? 8 : 4, sig, out);
}

void bot_pool_load(const wchar_t* dir) {
    if (dir != g_pool_dir) wcsncpy_s(g_pool_dir, dir, _TRUNCATE);
    wchar_t p[300];
    swprintf_s(p, L"%sbot_pool.txt", g_pool_dir);
    if (GetFileAttributesW(p) == INVALID_FILE_ATTRIBUTES) pool_write_new(p);
    // (Nov 16) the format's file, made from bot_pool.txt when that changed; it cannot be written: bot_pool.txt itself.
    // The reshuffle's salt first (it is part of the file's source line)
    {
        wchar_t sp[300];
        swprintf_s(sp, L"%sbot_pool_saved.ini", g_pool_dir);
        FILE* sf = nullptr;
        if (_wfopen_s(&sf, sp, L"r") == 0 && sf) {
            char sl[512];
            unsigned u;
            while (fgets(sl, sizeof sl, sf)) if (sscanf_s(sl, "salt=%u", &u) == 1) g_pool_salt = u;
            fclose(sf);
        }
    }
    wchar_t fp[300];
    pool_format_path(fp, 300, pool_fmt_ix());
    if (pool_ensure_format(pool_fmt_ix(), false) != -1) wcscpy_s(p, fp);
    g_pool.clear();
    FILE* f = nullptr;
    char line[512], name[16];
    if (_wfopen_s(&f, p, L"r") == 0 && f) {
        // (custom, Nov 11, the owner: "Leave all of the duplicates": a name listed again stays in the queue, as his Call
        // of Duty name file has it, so that bot comes up more often; pool_take never seats one name twice at once)
        // (custom, Nov 13) a Name*N line's N turns spread evenly through the queue: turn j of line i sits at
        // i + j * lines / N, the lines' own order kept (a file with no *N reads exactly as before)
        struct turn { double at; int line, copy; std::string name; };
        std::vector<std::pair<std::string, int>> lines;
        while (fgets(line, sizeof line, f)) {
            const char* c = line;
            while (*c == ' ' || *c == '\t') c++;
            if (*c == '#' || *c == ';') continue;
            int w = 1;
            if (pool_line(c, name, &w)) lines.push_back({ name, w });
        }
        fclose(f);
        std::vector<turn> turns;
        int nl = (int)lines.size();
        for (int i = 0; i < nl; i++)
            for (int j = 0; j < lines[i].second; j++)
                turns.push_back({ i + (double)j * nl / lines[i].second, i, j, lines[i].first });
        std::sort(turns.begin(), turns.end(), [](const turn& a, const turn& b) {
            return a.at != b.at ? a.at < b.at : a.line != b.line ? a.line < b.line : a.copy < b.copy; });
        for (const turn& t : turns) g_pool.push_back(t.name);
    }
    swprintf_s(p, L"%sbot_pool_saved.ini", g_pool_dir);
    g_pool_saved.clear();
    g_pool_next = 0;
    g_pool_next_fmt[0] = g_pool_next_fmt[1] = 0;
    if (_wfopen_s(&f, p, L"r") == 0 && f) {
        while (fgets(line, sizeof line, f)) {
            int v;
            unsigned u;
            // (Nov 16) each format's own position; next= (before the formats) is the 4v4 file's
            if (sscanf_s(line, "next4=%d", &v) == 1 || sscanf_s(line, "next=%d", &v) == 1) { g_pool_next_fmt[0] = v; continue; }
            if (sscanf_s(line, "next8=%d", &v) == 1) { g_pool_next_fmt[1] = v; continue; }
            if (sscanf_s(line, "salt=%u", &u) == 1) { g_pool_salt = u; continue; }
            if (strncmp(line, "saved=", 6) != 0) continue;
            char buf[512]; strcpy_s(buf, line + 6);
            char* ctx = nullptr;
            char* tier = strtok_s(buf, ",", &ctx);
            char* style = strtok_s(nullptr, ",", &ctx);
            if (!tier || !style || !ctx || !pool_clean(ctx, name)) continue;
            pool_saved sv{};
            strcpy_s(sv.name, name);
            sv.tier = (uint8_t)key_index(tier, TIER_KEY, HB_TIERS, 3);
            sv.style = (uint8_t)key_index(style, STYLE_KEY, HB_STYLES, HB_STYLE_ANY);
            if (!hb_style_fits(sv.tier, sv.style)) sv.style = HB_STYLE_ANY;   // (custom, Nov 14: no Demon Wheelman)
            g_pool_saved.push_back(sv);
        }
        fclose(f);
    }
    g_pool_next = g_pool_next_fmt[pool_fmt_ix()];
    if (g_pool_next < 0 || g_pool_next >= (int)g_pool.size()) g_pool_next = 0;
    // (custom, Nov 13) the people in the last match, by team (tools/play.py writes bot_pool_humans.txt at each team match's
    // start: a human=<team> line each); none known yet: you alone on Red
    memset(g_humans, 0, sizeof g_humans);
    g_me_points_team = -1;                               // (Nov 23: the player's own points only where matchmake says;
                                                         // the friends' ratings only with it)
    sr_open(g_pool_dir);                                 // (Nov 23: the skill ratings, native\bin\pg_ratings.txt)
    int people = 0;
    swprintf_s(p, L"%sbot_pool_humans.txt", g_pool_dir);
    if (_wfopen_s(&f, p, L"r") == 0 && f) {
        while (fgets(line, sizeof line, f)) {
            int t;
            if (sscanf_s(line, "human=%d", &t) == 1 && t >= 0 && t < HB_TEAMS_MAX) { g_humans[t]++; people++; }
        }
        fclose(f);
    }
    if (!people) g_humans[0] = 1;
}

int bot_pool_humans(int team) { return team >= 0 && team < HB_TEAMS_MAX ? g_humans[team] : 0; }

bool bot_pool_save() {
    if (!g_pool_dir[0]) return false;
    wchar_t p[300];
    swprintf_s(p, L"%sbot_pool_saved.ini", g_pool_dir);
    FILE* f = nullptr;
    if (_wfopen_s(&f, p, L"w") != 0 || !f) return false;
    fprintf(f, "; Bot Matchmaking (BOTS panel): the queue positions in bot_pool_4v4.txt and bot_pool_8v8.txt, the clans'\n"
               "; reshuffle, and each bot's saved difficulty and play style (saved=<difficulty>,<style>,<name>). A bot with\n"
               "; no line here takes the defaults.\n");
    g_pool_next_fmt[pool_fmt_ix()] = g_pool_next;        // (Nov 16) each format its own place in its own file
    fprintf(f, "next4=%d\nnext8=%d\nsalt=%u\n", g_pool_next_fmt[0], g_pool_next_fmt[1], g_pool_salt);
    for (const pool_saved& sv : g_pool_saved)
        fprintf(f, "saved=%s,%s,%s\n", tier_key(sv.tier), style_name(sv.style), sv.name);
    fclose(f);
    return true;
}

// (custom, Nov 16) the 4v4 or 8v8 file: the place in this one kept, that one read from its own
void bot_pool_set_format(uint32_t fmt) {
    fmt = fmt >= 8 ? 8u : 4u;
    if (fmt == hb_pool_format) return;
    if (g_pool_dir[0]) bot_pool_save();
    hb_pool_format = fmt;
    if (g_pool_dir[0]) bot_pool_load(g_pool_dir);
}

// (custom, Nov 16) the Settings tab's "Reshuffle clans": both files made again with a new spread
int bot_pool_reshuffle() {
    if (!g_pool_dir[0]) return -1;
    g_pool_salt = g_pool_salt * 2654435761u + 0x9E3779B9u + (uint32_t)GetTickCount();
    if (!bot_pool_save()) return -1;
    int a = pool_ensure_format(0, true), b = pool_ensure_format(1, true);
    bot_pool_load(g_pool_dir);
    return a < 0 || b < 0 ? -1 : a;
}

int bot_pool_size() { return (int)g_pool.size(); }
int bot_pool_saved_count() { return (int)g_pool_saved.size(); }
const char* bot_pool_upcoming(int k) {
    int n = (int)g_pool.size();
    return k >= 0 && k < n ? g_pool[(g_pool_next + k) % n].c_str() : "";
}

static pool_saved* pool_find_saved(const char* name) {
    for (pool_saved& sv : g_pool_saved) if (_stricmp(sv.name, name) == 0) return &sv;
    return nullptr;
}

bool bot_pool_saved_of(const char* name, int* tier, int* style) {
    pool_saved* sv = pool_find_saved(name);
    if (!sv) return false;
    if (tier) *tier = sv->tier;
    if (style) *style = sv->style;
    return true;
}

void bot_pool_remember(const hb_bot& b) {
    pool_saved* sv = pool_find_saved(b.name);
    if (!sv) {
        pool_saved n{};
        strcpy_s(n.name, b.name);
        g_pool_saved.push_back(n);
        sv = &g_pool_saved.back();
    }
    sv->tier = b.tier;
    sv->style = hb_style_fits(b.tier, b.style) ? b.style : HB_STYLE_ANY;   // (custom, Nov 14: no Demon Wheelman)
    bot_pool_save();
}

void bot_pool_forget(const char* name) {
    for (size_t k = 0; k < g_pool_saved.size(); k++)
        if (_stricmp(g_pool_saved[k].name, name) == 0) { g_pool_saved.erase(g_pool_saved.begin() + k); break; }
    bot_pool_save();
}

bool bot_pool_has(const char* name) {
    for (const std::string& n : g_pool) if (_stricmp(n.c_str(), name) == 0) return true;
    return false;
}

// (custom, Nov 11) the bot editor renamed a bot: its line in bot_pool.txt (the first of that name; every other line,
// note and the order as written) and its saved difficulty and play style follow it
void bot_pool_rename(const char* from, const char* to) {
    if (!g_pool_dir[0] || !from[0] || !to[0]) return;
    wchar_t p[300], tmp[310];
    swprintf_s(p, L"%sbot_pool.txt", g_pool_dir);
    swprintf_s(tmp, L"%s.tmp", p);
    FILE *in = nullptr, *out = nullptr;
    bool wrote = false;
    if (_wfopen_s(&in, p, L"rb") == 0 && in) {
        if (_wfopen_s(&out, tmp, L"wb") == 0 && out) {
            char line[512], name[16];
            bool done = false;
            while (fgets(line, sizeof line, in)) {
                const char* c = line;
                while (*c == ' ' || *c == '\t') c++;
                int w = 1;
                if (!done && *c != '#' && *c != ';' && pool_line(c, name, &w) && _stricmp(name, from) == 0) {
                    char nl[24]; sprintf_s(nl, w > 1 ? "*%d" : "", w);          // (Nov 13: a Name*N line keeps its turns)
                    fprintf(out, "%s%s%s", to, nl, strchr(line, '\r') ? "\r\n" : "\n");
                    done = true;
                    continue;
                }
                fputs(line, out);
            }
            fclose(out);
            wrote = true;
        }
        fclose(in);
        if (wrote) MoveFileExW(tmp, p, MOVEFILE_REPLACE_EXISTING);
    }
    if (pool_saved* sv = pool_find_saved(from)) strncpy_s(sv->name, to, 15);
    bot_pool_save();
    bot_pool_load(g_pool_dir);
}

// ---- the lobby's bot rows (custom, Nov 11): each bot's MCC emblem picture, native\bin\emblems\<name>.rgba. The
// profiles' come with the profile view's export; a pool bot's is drawn on request (tools/looks_export.py --emblems,
// in the background) and picked up once its file is there
static std::vector<std::string> g_emb_want, g_emb_wait, g_emb_none;   // (none: asked for, never came: not asked again)
static ULONGLONG g_emb_asked = 0, g_emb_check = 0;

unsigned long long bot_emblem(const char* name, unsigned long long (*make)(int w, int h, const unsigned char* rgba)) {
    if (!g_make_texture) g_make_texture = make;
    wchar_t ef[96]; swprintf_s(ef, L"emblems\\%S.rgba", name);
    char ek[64]; sprintf_s(ek, "emblem:%s", name);
    if (g_ntex >= COUNT(g_tex)) { texture_forget("np:"); texture_forget("emblem:"); }   // (a full cache: the lobby's go)
    if (const tex_entry* t = texture(ek, ef)) return (unsigned long long)t->id;
    for (const std::string& w : g_emb_want) if (_stricmp(w.c_str(), name) == 0) return 0;
    for (const std::string& w : g_emb_wait) if (_stricmp(w.c_str(), name) == 0) return 0;
    for (const std::string& w : g_emb_none) if (_stricmp(w.c_str(), name) == 0) return 0;
    if (!strchr(name, '"')) g_emb_want.push_back(name);
    return 0;
}

// (custom, Nov 17, the owner: "add my nameplate and emblem") the person's own emblem picture from the five numbers MCC
// keeps for it (report.cpp mcc_player_look): native\bin\emblems\_player_<numbers>.rgba, drawn once by brain/emblems.py
// --draw in the background (a new file when they change their emblem), picked up once it is there
unsigned long long player_emblem(const int32_t ids[5], unsigned long long (*make)(int w, int h, const unsigned char* rgba)) {
    if (!g_make_texture) g_make_texture = make;
    wchar_t ef[96]; swprintf_s(ef, L"emblems\\_player_%d_%d_%d_%d_%d.rgba", ids[0], ids[1], ids[2], ids[3], ids[4]);
    char ek[64]; sprintf_s(ek, "emblem:@me:%d.%d.%d.%d.%d", ids[0], ids[1], ids[2], ids[3], ids[4]);
    bool miss = false;
    for (int i = 0; i < g_ntex; i++)
        if (!strcmp(g_tex[i].key, ek)) { if (g_tex[i].id) return (unsigned long long)g_tex[i].id; miss = true; break; }
    wchar_t path[300]; bin_file(path, 300, ef);
    if (GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES) {
        static char asked[64];
        if (strcmp(asked, ek) == 0) return 0;               // (asked once for these numbers)
        strcpy_s(asked, ek);
        wchar_t root[260], py[MAX_PATH + 2], cmd[1200];
        if (!repo_root(root, 260)) return 0;
        hb_python(root, py, MAX_PATH + 2);
        swprintf_s(cmd, L"%s -I \"%s\\brain\\emblems.py\" --draw \"%s\" %d %d %d %d %d", py, root, path, ids[0], ids[1], ids[2],
                   ids[3], ids[4]);
        STARTUPINFOW si{}; si.cb = sizeof si;
        PROCESS_INFORMATION pi{};
        if (CreateProcessW(nullptr, cmd, nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi)) {
            CloseHandle(pi.hThread);
            CloseHandle(pi.hProcess);
        }
        return 0;
    }
    if (miss) {                                            // (tried before the file came: again, once a second)
        static ULONGLONG last;
        ULONGLONG now = GetTickCount64();
        if (now - last < 1000) return 0;
        last = now;
        texture_forget(ek);
    }
    if (g_ntex >= COUNT(g_tex)) { texture_forget("np:"); texture_forget("emblem:"); }
    const tex_entry* t = texture(ek, ef);
    return t ? (unsigned long long)t->id : 0;
}

// ---- MCC's nameplates (custom, Nov 11). The owner: "would you be able to locate the games files and give them actual
// player cards and emblems inside the games menus?" MCC keeps each player's nameplate (the card behind the name: a
// square for the emblem on its left, the art behind the name) as a PNG, <MCC>\Data\UI\NamePlates\Images\<image>.png
// (360 x 52, 540 of them), listed in <MCC>\Data\UI\playercustomization.xml (<Nameplate id image allow_team_color>).
// Read from the running MCC's own folder (its exe is <MCC>\MCC\Binaries\Win64), nothing copied: each bot wears one,
// drawn from its name (the blank one left out) or picked in the bot editor (its profile's "mcc.nameplate"). The lobby's
// rows, the bot card and MCC's own screens (native/report.cpp: the player's nameplate at +0x18) show it
struct np_entry { int id; std::string image; bool team; };
static std::vector<np_entry> g_np;
static std::wstring g_np_dir;
static std::wstring g_mcc_root;                          // MCC's folder (nameplates_load found it; the ranks too)

static std::string xml_attr(const std::string& tag, const char* key) {
    std::string k = std::string(" ") + key + "=\"";
    size_t a = tag.find(k);
    if (a == std::string::npos) { k[0] = '\t'; a = tag.find(k); }
    if (a == std::string::npos) return "";
    a += k.size();
    size_t z = tag.find('"', a);
    return z == std::string::npos ? "" : tag.substr(a, z - a);
}

// (Nov 11, live: Steam runs it as ...\mcc\binaries\win64\mcc-win64-shipping.exe, in lower case: the folder is matched
// in any case, or no nameplate was ever read)
std::wstring g_np_from;                                     // where they were read from (botcore logs it)
// MCC's folder from its exe's path (<MCC>\MCC\Binaries\Win64\..., any case), with its last backslash; false: not one
bool mcc_root_of(const wchar_t* exe, wchar_t* out, size_t cap) {
    wchar_t low[320];
    wcsncpy_s(low, exe, _TRUNCATE);
    _wcslwr_s(low);
    wchar_t* m = wcsstr(low, L"\\mcc\\binaries\\");
    if (!m) return false;
    wcsncpy_s(out, cap, exe, (size_t)(m - low) + 1);
    return true;
}
void nameplates_load(const wchar_t* mcc_root) {
    wchar_t root[320];
    if (mcc_root) wcsncpy_s(root, mcc_root, _TRUNCATE);
    else {
        wchar_t exe[320];
        GetModuleFileNameW(nullptr, exe, 320);
        if (!mcc_root_of(exe, root, 320)) { g_np_from = std::wstring(L"(no MCC folder in ") + exe + L")"; return; }
    }
    g_np_from = root;
    g_mcc_root = root;                                    // (the ranks are read from its pak: ranks_frame)
    g_np.clear();
    g_np_dir = std::wstring(root) + L"Data\\UI\\NamePlates\\Images\\";
    FILE* f = nullptr;
    if (_wfopen_s(&f, (std::wstring(root) + L"Data\\UI\\playercustomization.xml").c_str(), L"rb") != 0 || !f) return;
    std::string s;
    char buf[65536];
    for (size_t n; (n = fread(buf, 1, sizeof buf, f)) > 0;) s.append(buf, n);
    fclose(f);
    for (size_t c; (c = s.find("<!--")) != std::string::npos;) {     // (notes out: some hold old entries)
        size_t e = s.find("-->", c);
        s.erase(c, e == std::string::npos ? std::string::npos : e + 3 - c);
    }
    size_t a = s.find("<Nameplates>"), z = s.find("</Nameplates>");
    if (a == std::string::npos || z == std::string::npos) return;
    for (size_t p = s.find("<Nameplate", a + 1); p != std::string::npos && p < z; p = s.find("<Nameplate", p + 1)) {
        if (s.compare(p, 11, "<Nameplates") == 0) continue;
        size_t e = s.find('>', p);
        if (e == std::string::npos) break;
        std::string tag = s.substr(p, e - p);
        int id = atoi(xml_attr(tag, "id").c_str());
        std::string image = xml_attr(tag, "image");
        if (id <= 0 || image.empty() || image.size() > 60) continue;
        std::wstring png = g_np_dir + std::wstring(image.begin(), image.end()) + L".png";
        if (GetFileAttributesW(png.c_str()) == INVALID_FILE_ATTRIBUTES) continue;   // (one listed is not there: 200)
        g_np.push_back({ id, image, xml_attr(tag, "allow_team_color") == "true" });
    }
}

int nameplates_count() { return (int)g_np.size(); }
const wchar_t* nameplates_from() { return g_np_from.c_str(); }
static const np_entry* np_find(int id) {
    for (const np_entry& e : g_np) if (e.id == id) return &e;
    return nullptr;
}
int nameplate_id_at(int k) { return k >= 0 && k < (int)g_np.size() ? g_np[k].id : -1; }
int nameplate_index(int id) {
    for (int k = 0; k < (int)g_np.size(); k++) if (g_np[k].id == id) return k;
    return -1;
}

// the bot's nameplate: picked in the bot editor, else drawn from its name (the same every match), never the blank one
int bot_nameplate(const char* name) {
    if (g_np.empty() || !name || !name[0]) return -1;
    int k = profile_index(name);
    if (k >= 0) {
        int v = profile_over_get(k, "mcc.nameplate");
        if (v > 0 && np_find(v)) return v;
    }
    uint32_t h = name_look_seed(name) * 2654435761u;
    h ^= h >> 15;
    int n = (int)g_np.size();
    for (int t = 0; t < n; t++) {
        const np_entry& e = g_np[(h + (uint32_t)t) % (uint32_t)n];
        if (e.id != 1) return e.id;
    }
    return g_np[0].id;
}
bool nameplate_team(int id) { const np_entry* e = np_find(id); return e && e->team; }

// a PNG as RGBA (Windows' own decoder, WIC), malloc'd; nullptr when it cannot be read
static unsigned char* png_rgba(const wchar_t* path, int* w, int* h) {
    static bool com = false;
    if (!com) { HRESULT r = CoInitializeEx(nullptr, COINIT_MULTITHREADED); com = SUCCEEDED(r) || r == RPC_E_CHANGED_MODE; }
    IWICImagingFactory* fac = nullptr;
    if (FAILED(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&fac)))) return nullptr;
    IWICBitmapDecoder* dec = nullptr;
    IWICBitmapFrameDecode* fr = nullptr;
    IWICFormatConverter* cv = nullptr;
    unsigned char* px_ = nullptr;
    UINT W = 0, H = 0;
    if (SUCCEEDED(fac->CreateDecoderFromFilename(path, nullptr, GENERIC_READ, WICDecodeMetadataCacheOnDemand, &dec)) &&
        SUCCEEDED(dec->GetFrame(0, &fr)) && SUCCEEDED(fac->CreateFormatConverter(&cv)) &&
        SUCCEEDED(cv->Initialize(fr, GUID_WICPixelFormat32bppRGBA, WICBitmapDitherTypeNone, nullptr, 0,
                                 WICBitmapPaletteTypeCustom)) &&
        SUCCEEDED(cv->GetSize(&W, &H)) && W && H && W <= 4096 && H <= 4096) {
        px_ = (unsigned char*)malloc((size_t)W * H * 4);
        if (px_ && FAILED(cv->CopyPixels(nullptr, W * 4, W * H * 4, px_))) { free(px_); px_ = nullptr; }
    }
    if (cv) cv->Release();
    if (fr) fr->Release();
    if (dec) dec->Release();
    fac->Release();
    if (px_) { *w = (int)W; *h = (int)H; }
    return px_;
}

bool nameplate_decode(int id, int* w, int* h) {             // (native/pool_test.cpp: the PNG reads)
    const np_entry* e = np_find(id);
    if (!e) return false;
    unsigned char* p = png_rgba((g_np_dir + std::wstring(e->image.begin(), e->image.end()) + L".png").c_str(), w, h);
    free(p);
    return p != nullptr;
}

// a nameplate as a texture (the cache's "np:<id>"); 0 when it is not there. A full cache lets go of the lobby's
// emblems and nameplates (read again as wanted: Bot Matchmaking shows new bots all evening)
unsigned long long nameplate_tex(int id, unsigned long long (*make)(int w, int h, const unsigned char* rgba)) {
    if (!g_make_texture) g_make_texture = make;
    const np_entry* e = np_find(id);
    if (!e || !g_make_texture) return 0;
    char key[24]; sprintf_s(key, "np:%d", id);
    for (int i = 0; i < g_ntex; i++) if (!strcmp(g_tex[i].key, key)) return (unsigned long long)g_tex[i].id;
    if (g_ntex >= COUNT(g_tex)) { texture_forget("np:"); texture_forget("emblem:"); }
    if (g_ntex >= COUNT(g_tex)) return 0;
    tex_entry& t = g_tex[g_ntex++];
    strncpy_s(t.key, key, _TRUNCATE);
    t.id = ImTextureID_Invalid; t.w = t.h = 0;
    int w = 0, h = 0;
    if (unsigned char* p = png_rgba((g_np_dir + std::wstring(e->image.begin(), e->image.end()) + L".png").c_str(), &w, &h)) {
        t.id = g_make_texture(w, h, p); t.w = w; t.h = h;
        free(p);
    }
    return (unsigned long long)t.id;
}

// ---- MCC's account ranks (custom, Nov 11). The owner: "Look up all of mcc ranks and instead just give a bot a random
// ranking emblem like i have based on their difficulty. So demon gets the max or close to max and the other bots fill
// based on the difficulty". MCC's badge beside a player's name is a tour's shield with the level's insignia on it
// ("Tour 6, Level 26 Colonel"): tours 1-10 of 30 levels each (Rookie .. Colonel .. General), tour 11 the gold eagle with
// no levels, the top. Read from MCC's pak by tools/mcc_ranks.py into native\bin\ranks (tour_NN / level_NN .rgba,
// index.txt), run here in the background when the folder is missing. A bot's rank: drawn from its name within its
// difficulty's tours (RANK_TOURS), the same every match while its difficulty is
static char g_rank_name[31][32];                         // level 1-30's names (index.txt)
static int g_rank_tours = 0;                             // tours read (11), 0: not yet
static bool g_rank_max[12];                              // the tour has no levels (the last: the eagle)
static ULONGLONG g_rank_asked = 0, g_rank_check = 0;
// the tours each difficulty's bots are drawn from, [first, last] (tier order: Easy, Normal, Heroic, Legendary, Scaling,
// Demon, Blind, Tactician, Mythic): Demon the top two (the eagle, or tour 10 near General), Mythic between Legendary's
// and Demon's; Noble (Nov 20) Demon's
static const int RANK_TOURS[HB_TIERS][2] = { {1, 2}, {2, 4}, {4, 6}, {6, 9}, {5, 8}, {10, 11}, {6, 9}, {5, 7}, {8, 10},
                                             {10, 11}, {10, 11} };   // (Dec 3: Experimental, Noble's)

static void ranks_load() {
    wchar_t p[300];
    bin_file(p, 300, L"ranks\\index.txt");
    FILE* f = nullptr;
    if (_wfopen_s(&f, p, L"r") != 0 || !f) return;
    char line[128];
    int tours = 0;
    while (fgets(line, sizeof line, f)) {
        for (char* c = line; *c; c++) if (*c == '\r' || *c == '\n') *c = 0;
        int n;
        char rest[64] = "";
        if (sscanf_s(line, "tour=%d|%63s", &n, rest, (unsigned)sizeof rest) == 2 && n >= 1 && n <= 11) {
            g_rank_max[n] = strcmp(rest, "max") == 0;
            tours = n > tours ? n : tours;
        } else if (sscanf_s(line, "level=%d|", &n) == 1 && n >= 1 && n <= 30) {
            const char* bar = strchr(line, '|');
            if (bar) strncpy_s(g_rank_name[n], bar + 1, _TRUNCATE);
        }
    }
    fclose(f);
    if (tours) { g_rank_tours = tours; texture_forget("rank:"); }   // (pictures tried before they were there)
}

void ranks_frame() {
    if (g_rank_tours) return;
    ULONGLONG now = GetTickCount64();
    if (now - g_rank_check < 2000) return;
    g_rank_check = now;
    ranks_load();
    if (g_rank_tours || g_rank_asked || g_mcc_root.empty() || !g_prof_path[0]) return;
    wchar_t root[260], out[300];
    if (!repo_root(root, 260)) return;
    bin_file(out, 300, L"ranks");
    std::wstring mcc = g_mcc_root;
    while (!mcc.empty() && mcc.back() == L'\\') mcc.pop_back();       // (a "\" before the quote would escape it)
    wchar_t py[MAX_PATH + 2]; hb_python(root, py, MAX_PATH + 2);
    std::wstring cmd = std::wstring(py) + L" -I \"" + root + L"\\tools\\mcc_ranks.py\" extract \"" + mcc + L"\" \"" + out + L"\"";
    std::vector<wchar_t> buf(cmd.begin(), cmd.end());
    buf.push_back(0);
    STARTUPINFOW si{}; si.cb = sizeof si;
    PROCESS_INFORMATION pi{};
    if (CreateProcessW(nullptr, buf.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi)) {
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }
    g_rank_asked = now;
}

int ranks_count() { return g_rank_tours; }
const char* rank_level_name(int level) { return level >= 1 && level <= 30 ? g_rank_name[level] : ""; }

// the bot's rank from its name and difficulty: a tour of its difficulty's, a level 1-30 (0 on the eagle); Demon's tour 10
// at level 20 or over
void bot_rank(const char* name, int tier, int* tour, int* level) {
    if (tier < 0 || tier >= HB_TIERS) tier = 3;
    uint32_t s = name_look_seed(name) ^ (0x9E3779B9u * (uint32_t)(tier + 1));
    s = s * 2654435761u; s ^= s >> 13; s *= 0x85EBCA6Bu; s ^= s >> 16;
    int lo = RANK_TOURS[tier][0], hi = RANK_TOURS[tier][1];
    int t = lo + (int)(s % (uint32_t)(hi - lo + 1));
    int lv = 1 + (int)((s >> 8) % 30u);
    if ((tier == HB_TIER_DEMON || tier == HB_TIER_NOBLE || tier == HB_TIER_EXPERIMENTAL) && t == 10 && lv < 20) lv = 20 + (int)((s >> 16) % 11u);
    bool max = t == 11 && (g_rank_tours ? g_rank_max[11] : true);
    *tour = t;
    *level = max ? 0 : lv;
}

// MCC's badge at c, h high: the tour's shield, the level's insignia on it (none on the eagle)
void rank_badge(ImDrawList* dl, ImVec2 c, float h, int tour, int level, float a) {
    if (!g_rank_tours || !g_make_texture) return;
    char k[24]; wchar_t f[48];
    sprintf_s(k, "rank:t%02d", tour); swprintf_s(f, L"ranks\\tour_%02d.rgba", tour);
    ImU32 col = IM_COL32(255, 255, 255, (int)(255 * (a < 0 ? 0 : a > 1 ? 1 : a)));
    if (const tex_entry* t = texture(k, f)) dl->AddImage(t->id, ImVec2(c.x - h * 0.5f, c.y - h * 0.5f), ImVec2(c.x + h * 0.5f, c.y + h * 0.5f),
                                                       ImVec2(0, 0), ImVec2(1, 1), col);
    if (level >= 1 && level <= 30) {
        sprintf_s(k, "rank:l%02d", level); swprintf_s(f, L"ranks\\level_%02d.rgba", level);
        float r = h * 0.29f;
        if (const tex_entry* t = texture(k, f)) dl->AddImage(t->id, ImVec2(c.x - r, c.y - r), ImVec2(c.x + r, c.y + r),
                                                           ImVec2(0, 0), ImVec2(1, 1), col);
    }
}

void bot_emblems_frame() {
    ranks_frame();                                       // (custom, Nov 11: MCC's ranks, read once they are there)
    ULONGLONG now = GetTickCount64();
    if (!g_emb_wait.empty() && now - g_emb_check > 500) {      // drawn since: its next texture() reads the file
        g_emb_check = now;
        for (size_t k = 0; k < g_emb_wait.size(); k++) {
            wchar_t ef[96], path[300]; swprintf_s(ef, L"emblems\\%S.rgba", g_emb_wait[k].c_str());
            bin_file(path, 300, ef);
            bool there = GetFileAttributesW(path) != INVALID_FILE_ATTRIBUTES;
            if (there || now - g_emb_asked > 30000) {
                char ek[64]; sprintf_s(ek, "emblem:%s", g_emb_wait[k].c_str());
                if (there) texture_forget(ek);
                else g_emb_none.push_back(g_emb_wait[k]);      // (no emblem art extracted: the row's plain badge)
                g_emb_wait.erase(g_emb_wait.begin() + k--);
            }
        }
    }
    if (g_emb_want.empty() || now - g_emb_asked < 5000 || !g_prof_path[0]) return;
    wchar_t root[260];
    if (!repo_root(root, 260)) { g_emb_want.clear(); return; }
    wchar_t py[MAX_PATH + 2]; hb_python(root, py, MAX_PATH + 2);
    std::wstring cmd = std::wstring(py) + L" -I \"" + root + L"\\tools\\looks_export.py\" --emblems \"" + g_prof_path + L"\"";
    for (const std::string& n : g_emb_want) {
        wchar_t w[40]; swprintf_s(w, L" \"%S\"", n.c_str());
        cmd += w;
    }
    std::vector<wchar_t> buf(cmd.begin(), cmd.end());
    buf.push_back(0);
    STARTUPINFOW si{}; si.cb = sizeof si;
    PROCESS_INFORMATION pi{};
    if (CreateProcessW(nullptr, buf.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi)) {
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }
    g_emb_asked = now;
    g_emb_wait.insert(g_emb_wait.end(), g_emb_want.begin(), g_emb_want.end());
    g_emb_want.clear();
}

// seat i takes the next pool name no other seat holds, and that bot's saved settings; false: none free
// ---- (custom, Nov 16) clans fit whole. The owner: clans "trump team balance", "the teams have to always remained
// balanced", "I don't want a clan member of theirs on my team". A party: a clan's bots in the lobby (any of its bots,
// seated or not by a pull)
static int pool_teams(const hb_roster& r) { return r.teams < 2 ? 2 : r.teams > HB_TEAMS_MAX ? HB_TEAMS_MAX : r.teams; }

// each party (a clan with its bots counted) onto one team, every party whole: room is each team's bot seats left
static bool parties_place(std::vector<int>& sizes, size_t k, std::vector<int>& room) {
    if (k == sizes.size()) return true;
    for (size_t t = 0; t < room.size(); t++) {
        if (room[t] < sizes[k]) continue;
        bool same = false;                               // (two teams with the same room left: one tried is enough)
        for (size_t u = 0; u < t; u++) if (room[u] == room[t]) { same = true; break; }
        if (same) continue;
        room[t] -= sizes[k];
        if (parties_place(sizes, k + 1, room)) return true;
        room[t] += sizes[k];
    }
    return false;
}

static bool parties_fit(std::vector<int> sizes, std::vector<int> room) {
    std::sort(sizes.begin(), sizes.end(), [](int a, int b) { return a > b; });
    while (!sizes.empty() && sizes.back() < 2) sizes.pop_back();   // (one bot of a clan goes anywhere)
    return parties_place(sizes, 0, room);
}

// the parties among the seats named (seat skip left out, name added), each clan's count
static std::vector<int> seated_parties(const hb_roster& r, int skip, const char* name) {
    std::unordered_map<std::string, int> n;
    for (int i = 0; i < r.n; i++) {
        if (i == skip || !r.bot[i].name[0]) continue;
        const char* c = profile_clan_of(r.bot[i].name);
        if (c[0]) n[pool_key(c)]++;
    }
    if (name && name[0]) { const char* c = profile_clan_of(name); if (c[0]) n[pool_key(c)]++; }
    std::vector<int> s;
    for (auto& kv : n) s.push_back(kv.second);
    return s;
}

static std::vector<int> team_seats(const hb_roster& r) {
    std::vector<int> room(pool_teams(r), 0);
    for (int i = 0; i < r.n; i++) if (r.bot[i].team < room.size()) room[r.bot[i].team]++;
    return room;
}

// seat i may take this name: every clan in the lobby still fits whole on one team
static bool pool_fits(const hb_roster& r, int i, const char* name) {
    return parties_fit(seated_parties(r, i, name), team_seats(r));
}

// the biggest party a lobby takes: the format's (4 or 8), and no more than the seats of the biggest team without people
// on it (the team a party lines up on), else of the biggest team
static int party_cap(const hb_roster& r) {
    std::vector<int> room = team_seats(r);
    int free_most = 0, most = 0;
    for (size_t t = 0; t < room.size(); t++) {
        if (room[t] > most) most = room[t];
        if (!g_humans[t] && room[t] > free_most) free_most = room[t];
    }
    int cap = free_most > 0 ? free_most : most, f = hb_pool_format >= 8 ? 8 : 4;
    return cap < f ? cap : f;
}

static bool pool_take(hb_roster& r, int i, bool fit = false) {
    int n = (int)g_pool.size();
    for (int k = 0; k < n; k++) {
        int j = (g_pool_next + k) % n;
        if (name_taken(r, g_pool[j].c_str(), i)) continue;
        if (fit && !pool_fits(r, i, g_pool[j].c_str())) continue;   // (Nov 16: one clan too many: passed over)
        strcpy_s(r.bot[i].name, g_pool[j].c_str());
        g_pool_next = (j + 1) % n;
        int t, st;
        if (bot_pool_saved_of(r.bot[i].name, &t, &st)) { r.bot[i].tier = (uint8_t)t; r.bot[i].style = (uint8_t)st; }
        return true;
    }
    return false;
}

static void roster_name_own(hb_roster& r, int i, uint32_t seed);

// ---- (custom, Nov 13) parties and team points. The owner: bots with the same clan tag "are always on the same team"
// and load in together; "a point system to each difficulty so when a lobby is made that bots are balanced to each team
// based on the overall points per team", only the seats' own bots ("I don't want the script to search out perfect
// teams"), a human 20, Demon 12, Legendary, Blind and Scaling 8, Tactician 5, Heroic 3, Normal 2, Easy 1; of the most
// even splits "40% B style and 60% A style" (A: the Demons stacked on one team, B: spread)
static uint32_t g_pool_rng = 0;
void bot_pool_seed(uint32_t s) { g_pool_rng = s | 1; }
static uint32_t& pool_rng() {
    if (!g_pool_rng) g_pool_rng = (GetTickCount() * 2654435761u) | 1;
    return g_pool_rng;
}
// (Nov 23, the owner: "the teams would balance by total skill rating per team") a seat's worth is its bot's skill
// rating (skill_rating.cpp: saved by name, within its difficulty's range), in place of the points (Nov 13: Easy 1 to
// Demon 12, a human 20)
static int seat_rating(const hb_bot& b) { return sr_bot(b.name, b.tier); }
// a Demon for the balance's Demon stacking: Demon, and Noble (Nov 20: Demon's base)
static int demon_base(int tier) { return tier == HB_TIER_DEMON || tier == HB_TIER_NOBLE || tier == HB_TIER_EXPERIMENTAL; }
// (Nov 23) the people: the player at their own rating on the team bot_pool_matchmake seats them on, each friend who
// joined at theirs on the team it gave them; anyone else (another lobby's people) 1600
void bot_pool_set_people_ratings(int me, const int* friends, int n) {
    g_me_points = me > 0 ? me : SR_PERSON_START;
    g_nfriends = friends && n > 0 ? (n > HB_ROSTER_MAX ? HB_ROSTER_MAX : n) : 0;
    for (int i = 0; i < g_nfriends; i++) { g_friend_rating[i] = friends[i] > 0 ? friends[i] : SR_PERSON_START; g_friend_team[i] = -1; }
}
static int people_points(int team, int humans) {
    int p = humans * SR_PERSON_START;
    if (humans > 0 && g_me_points_team >= 0) {
        if (team == g_me_points_team) p += g_me_points - SR_PERSON_START;
        for (int i = 0; i < g_nfriends; i++) if (g_friend_team[i] == team) p += g_friend_rating[i] - SR_PERSON_START;
    }
    return p;
}
int roster_team_points(const hb_roster& r, int team) {
    int p = people_points(team, bot_pool_humans(team));
    for (int i = 0; i < r.n; i++) if (r.bot[i].team == team) p += seat_rating(r.bot[i]);
    return p;
}

// seat i takes this pool name (a clanmate pulled forward): its saved settings come with it, the queue position stays
static void pool_take_name(hb_roster& r, int i, const char* name) {
    strcpy_s(r.bot[i].name, name);
    int t, st;
    if (bot_pool_saved_of(name, &t, &st)) { r.bot[i].tier = (uint8_t)t; r.bot[i].style = (uint8_t)st; }
}

// a free clanmate of clan from the queue position on (the whole queue, round), or nullptr
static const char* pool_clanmate(const hb_roster& r, int i, const char* clan) {
    int n = (int)g_pool.size();
    for (int k = 0; k < n; k++) {
        const char* nm = g_pool[(g_pool_next + k) % n].c_str();
        if (!name_taken(r, nm, i) && _stricmp(profile_clan_of(nm), clan) == 0) return nm;
    }
    return nullptr;
}

struct pb_block { int seat[HB_ROSTER_MAX]; int n, pts, demons, pin; };   // pin: its team kept (-1 none)

static char g_balance_note[200];                         // (Nov 16) the last deal's split or swap
const char* roster_balance_note() { return g_balance_note; }

void roster_point_balance(hb_roster& r, const int humans[HB_TEAMS_MAX], uint32_t& rng, const uint8_t* pinned) {
    int nt = r.teams < 2 ? 2 : r.teams > HB_TEAMS_MAX ? HB_TEAMS_MAX : r.teams;
    int cap[HB_TEAMS_MAX] = {}, total[HB_TEAMS_MAX] = {};
    for (int i = 0; i < r.n; i++) if (r.bot[i].team < nt) cap[r.bot[i].team]++;   // (team sizes as seated: kept)
    std::vector<int> tl;
    for (int t = 0; t < nt; t++) {
        total[t] = people_points(t, humans[t]);
        if (cap[t]) tl.push_back(t);
    }
    if (tl.size() < 2) return;
    // the blocks: a party (one clan tag) moves as one, whole (Nov 16: it was cut to the biggest team's size); everyone
    // else alone. (Nov 16, Project Noble) pinned seats (the person's invited party) are one block that keeps its team
    std::vector<pb_block> bl;
    std::vector<std::string> clans;
    for (int i = 0; i < r.n; i++) {
        if (r.bot[i].team >= nt) continue;
        bool pin = pinned && pinned[i];
        const char* c = pin ? "\x01party" : profile_clan_of(r.bot[i].name);
        int k = -1;
        if (c[0]) for (int j = 0; j < (int)bl.size(); j++)
            if (!clans[j].empty() && _stricmp(clans[j].c_str(), c) == 0) { k = j; break; }
        if (k < 0) {
            pb_block nb{};
            nb.pin = pin ? r.bot[i].team : -1;
            bl.push_back(nb); clans.push_back(c); k = (int)bl.size() - 1;
        }
        pb_block& b = bl[k];
        b.seat[b.n++] = i;
        b.pts += seat_rating(r.bot[i]);
        b.demons += demon_base(r.bot[i].tier);
    }
    // (Nov 16) parties that cannot all go whole onto a team each (a lobby made by hand: Bot Matchmaking never deals one):
    // the biggest gives its last bots up, one at a time, until they fit; the note says which clan was split
    {
        std::vector<int> room;
        for (int t : tl) {
            int pinned_n = 0;                            // (the pinned party's seats are not room for a clan)
            for (const pb_block& b : bl) if (b.pin == t) pinned_n += b.n;
            room.push_back(cap[t] - pinned_n);
        }
        for (int guard = 0; guard < HB_ROSTER_MAX; guard++) {
            std::vector<int> sizes;
            int big = -1;
            for (int j = 0; j < (int)bl.size(); j++) if (bl[j].pin < 0 && !clans[j].empty() && bl[j].n >= 2) {
                sizes.push_back(bl[j].n);
                if (big < 0 || bl[j].n > bl[big].n) big = j;
            }
            if (big < 0 || parties_fit(sizes, room)) break;
            pb_block& b = bl[big];
            int s = b.seat[--b.n];
            b.pts -= seat_rating(r.bot[s]);
            b.demons -= demon_base(r.bot[s].tier);
            pb_block one{};
            one.pin = -1;
            one.seat[one.n++] = s;
            one.pts = seat_rating(r.bot[s]);
            one.demons = demon_base(r.bot[s].tier);
            bl.push_back(one); clans.push_back("");
            sprintf_s(g_balance_note, "[%s] had more bots than fit on one team: %s and any more were split off.",
                      profile_clan_of(r.bot[s].name), r.bot[s].name);
        }
    }
    // a party is a block of a clan's 2+ bots; it lines up on a team without people when it can (the owner: no clan
    // member of theirs on his team)
    std::vector<uint8_t> party(bl.size());
    for (size_t j = 0; j < bl.size(); j++) party[j] = bl[j].pin < 0 && !clans[j].empty() && bl[j].n >= 2;
    for (int j = (int)bl.size() - 1; j > 0; j--) {        // (ties broken at random)
        int k = rint(rng, j + 1);
        std::swap(bl[j], bl[k]);
        std::swap(party[j], party[k]);
    }
    int nb = (int)bl.size();
    std::vector<int> at(nb, tl[0]);
    if (tl.size() == 2 && nb <= 20) {
        // two teams: every split of the blocks that keeps the team sizes; the fewest party bots on a team with people
        // (Nov 16), then the smallest gap in points; of those, A style (the Demons 2+ apart) 60% of the time, B style
        // (spread) 40%, one at random; one style missing: the other. (Nov 23, skill ratings: a gap within SR_TIE, 50, of
        // the smallest counts as even, or ratings that rarely tie would leave the 60/40 nothing to choose from)
        int a = tl[0], b2 = tl[1], best = 1 << 30, best_with = 1 << 30, all_d = 0;
        for (const pb_block& b : bl) all_d += b.demons;
        struct split { uint32_t m; int with, gap; bool stacked; };
        std::vector<split> splits;
        for (uint32_t m = 0; m < (1u << nb); m++) {
            int n = 0, p = 0, d = 0, with = 0;
            bool pin_ok = true;                          // (the pinned party on its own team)
            for (int j = 0; j < nb && pin_ok; j++) if (bl[j].pin >= 0) pin_ok = (m >> j & 1 ? a : b2) == bl[j].pin;
            if (!pin_ok) continue;
            for (int j = 0; j < nb; j++) if (m >> j & 1) { n += bl[j].n; p += bl[j].pts; d += bl[j].demons; }
            if (n != cap[a]) continue;
            for (int j = 0; j < nb; j++) if (party[j] && humans[m >> j & 1 ? a : b2]) with += bl[j].n;
            int pa = total[a] + p, pb = total[b2];
            for (int j = 0; j < nb; j++) if (!(m >> j & 1)) pb += bl[j].pts;
            int gap = abs(pa - pb);
            if (with > best_with || (with == best_with && gap > best + SR_TIE)) continue;
            if (with < best_with) { best_with = with; best = gap; }
            else if (gap < best) best = gap;
            splits.push_back({ m, with, gap, abs(d - (all_d - d)) >= 2 });
        }
        std::vector<uint32_t> stacked, spread;
        for (const split& s : splits)
            if (s.with == best_with && s.gap <= best + SR_TIE) (s.stacked ? stacked : spread).push_back(s.m);
        if (stacked.empty() && spread.empty()) return;
        bool use_a = stacked.size() && (spread.empty() || rint(rng, 100) < 60);
        const std::vector<uint32_t>& pick = use_a ? stacked : spread;
        uint32_t m = pick[rint(rng, (int)pick.size())];
        for (int j = 0; j < nb; j++) at[j] = m >> j & 1 ? a : b2;
    } else {
        // three or more teams: the strongest blocks first, each to the lowest total with room; then equal-size blocks
        // swapped between teams while that brings the totals closer
        std::vector<int> order(nb);
        for (int j = 0; j < nb; j++) order[j] = j;
        std::stable_sort(order.begin(), order.end(), [&](int x, int y) {
            return (bl[x].pin >= 0) != (bl[y].pin >= 0) ? bl[x].pin >= 0 : bl[x].pts > bl[y].pts; });   // (pinned first)
        int room[HB_TEAMS_MAX];
        for (int t = 0; t < nt; t++) room[t] = cap[t];
        for (int j : order) {
            int to = bl[j].pin >= 0 && bl[j].pin < nt ? bl[j].pin : -1;
            if (to < 0 && party[j])                              // (Nov 16: a party to a team without people first)
                for (int t : tl) if (!humans[t] && room[t] >= bl[j].n && (to < 0 || total[t] < total[to])) to = t;
            if (to < 0)
                for (int t : tl) if (room[t] >= bl[j].n && (to < 0 || total[t] < total[to])) to = t;
            if (to < 0) for (int t : tl) if (to < 0 || room[t] > room[to]) to = t;   // (a party too big for any room left)
            at[j] = to; room[to] -= bl[j].n; total[to] += bl[j].pts;
        }
        auto spread_of = [&]() { long long s = 0; for (int t : tl) s += (long long)total[t] * total[t]; return s; };
        for (int guard = 0; guard < 200; guard++) {
            bool better = false;
            for (int x = 0; x < nb && !better; x++)
                for (int y = x + 1; y < nb && !better; y++) {
                    if (at[x] == at[y] || bl[x].n != bl[y].n || bl[x].pts == bl[y].pts || bl[x].pin >= 0 || bl[y].pin >= 0)
                        continue;
                    long long was = spread_of();
                    int tx = at[x], ty = at[y], dp = bl[x].pts - bl[y].pts;
                    total[tx] -= dp; total[ty] += dp;
                    if (spread_of() < was) { at[x] = ty; at[y] = tx; better = true; }
                    else { total[tx] += dp; total[ty] -= dp; }
                }
            if (!better) break;
        }
        for (int t = 0; t < nt; t++) if (room[t] < 0) return;   // (could not keep the sizes: the seats as they were)
    }
    for (int j = 0; j < nb; j++)
        for (int k = 0; k < bl[j].n; k++) r.bot[bl[j].seat[k]].team = (uint8_t)at[j];
}

int bot_pool_rotate(hb_roster& r, uint32_t difficulty) {
    bot_pool_load(g_pool_dir);                           // (names added to the file since)
    if (g_pool.empty() || r.n == 0) return 0;
    // the difficulty a new bot without saved settings takes: the one the unsaved seats share (all Heroic around a
    // saved Demon: Heroic), else the "for everyone" choice dealt by seat (Mixed's deal)
    int shared = -1;
    bool one = true;
    for (int i = 0; i < r.n; i++) {
        if (pool_find_saved(r.bot[i].name)) continue;
        if (shared < 0) shared = r.bot[i].tier;
        else if (shared != r.bot[i].tier) one = false;
    }
    for (int i = 0; i < r.n; i++) r.bot[i].name[0] = 0;
    // (Nov 13) a party loads in together: a bot in a clan brings its free clanmates into the next seats (from anywhere in
    // the queue, the queue position kept). (Nov 16, the owner: parties "up to 4 or up to 8 depending on which format",
    // "for the clans with more members, usually include the max party size") 85% of the time, up to the format's party
    // size and the seats of the team it lines up on (party_cap); a lobby never takes more of a clan than fit whole on one
    // team (pool_fits: that bot passed over)
    uint32_t& rng = pool_rng();
    g_balance_note[0] = 0;
    char clan[16] = "";
    int pull = 0, filled = 0;
    std::unordered_set<std::string> rolled;              // (one roll a clan a lobby: its first bot's)
    for (int i = 0; i < r.n; i++) {
        r.bot[i].tier = (uint8_t)(one && shared >= 0 ? shared : roster_difficulty_tier(difficulty, i));
        r.bot[i].style = HB_STYLE_ANY;
        if (pull > 0) {
            const char* mate = pool_clanmate(r, i, clan);
            if (mate && pool_fits(r, i, mate)) { pool_take_name(r, i, mate); filled++; pull--; continue; }
            pull = 0;
        }
        if (pool_take(r, i, true)) {
            filled++;
            const char* c = profile_clan_of(r.bot[i].name);
            if (c[0] && rolled.insert(pool_key(c)).second && rint(rng, 100) < 85) {
                int have = 0;
                for (int k = 0; k <= i; k++) have += _stricmp(profile_clan_of(r.bot[k].name), c) == 0;
                strcpy_s(clan, c);
                pull = party_cap(r) - have;
            }
        }
        else roster_name_own(r, i, (uint32_t)GetTickCount() + 7919u * (uint32_t)i);   // (a pool smaller than the seats)
    }
    // (Nov 13) the teams dealt by points: parties together, the people of the last match counted
    if (!hb_panel_firefight) roster_point_balance(r, g_humans, rng);
    bot_pool_save();
    return filled;
}

// (custom, Nov 11) one seat's bot out, the next pool bot in (the lobby's bot menu, "Swap for next bot"): its saved
// settings, else the difficulty the other unsaved seats share (else the "for everyone" one's) and any play style.
// False when no pool bot is free
bool bot_pool_swap(hb_roster& r, int i, uint32_t difficulty) {
    if (i < 0 || i >= r.n || g_pool.empty()) return false;
    int shared = -1;
    bool one = true;
    for (int k = 0; k < r.n; k++) {
        if (k == i || pool_find_saved(r.bot[k].name)) continue;
        if (shared < 0) shared = r.bot[k].tier;
        else if (shared != r.bot[k].tier) one = false;
    }
    hb_bot keep = r.bot[i];
    uint8_t tier = (uint8_t)(one && shared >= 0 ? shared : roster_difficulty_tier(difficulty, i));
    int start = g_pool_next;
    for (int tries = 0; tries < 2; tries++) {                // (its own name next in the queue: the one after it)
        r.bot[i].name[0] = 0;
        r.bot[i].tier = tier;
        r.bot[i].style = HB_STYLE_ANY;
        if (!pool_take(r, i, true)) break;           // (Nov 16: never a clan too many for one team)
        if (_stricmp(r.bot[i].name, keep.name) != 0) { bot_pool_save(); return true; }
    }
    r.bot[i] = keep;
    g_pool_next = start;
    return false;
}

// (custom, Nov 16, Project Noble: proving_grounds.cpp) a matchmade lobby: two teams of `size` players, the person on
// party_team (a seat less of bots there). The person's invited party first, pinned to their team; then of the last
// lobby's other bots each clan (or bot alone) stays keep_pct% of the time; the seats left take the pool's next bots as
// bot_pool_rotate takes them (a clan's first bot pulls its clanmates 85% of the time, a lobby never more of a clan than
// fit whole on one team). Teams dealt by points with the person counted, the party kept on their team. pinned[i]: seat
// i is the party's. Returns the bots new to the lobby. (Nov 24, the owner's Multi Team: "4 teams of 3") nteams teams
// of `size` (Arena 4, Big Team Battle 8, Double Team 2)
int bot_pool_matchmake(hb_roster& r, int size, const char (*party)[16], int nparty, int party_team, int keep_pct,
                       uint32_t difficulty, uint8_t pinned[HB_ROSTER_MAX], int* people, int npeople, int nteams) {
    bot_pool_load(g_pool_dir);
    nteams = nteams < 2 ? 2 : nteams > HB_TEAMS_MAX ? HB_TEAMS_MAX : nteams;
    size = size < 1 ? 1 : size * nteams > HB_ROSTER_MAX + 1 ? (HB_ROSTER_MAX + 1) / nteams : size;   // (Double Team: 2)
    party_team = party_team >= 0 && party_team < nteams ? party_team : 0;
    int other = party_team == 0 ? 1 : 0, want[HB_TEAMS_MAX] = {}, have[HB_TEAMS_MAX] = {};
    memset(g_humans, 0, sizeof g_humans);
    g_humans[party_team] = 1;                            // (the person: the clans line up on the other team)
    g_me_points_team = party_team;                       // (Nov 23: counted at their own points)
    // (Nov 17) the friends who joined: each on the team MCC has them on, a seat of bots fewer there; one whose team is
    // not known yet on the team with fewer people
    for (int p = 0; people && p < npeople; p++) {
        int t = people[p];
        if (t < 0 || t >= nteams) {                      // (the team with the fewest people; a tie: the first)
            t = 0;
            for (int u = 1; u < nteams; u++) if (g_humans[u] < g_humans[t]) t = u;
        }
        people[p] = t;
        g_humans[t]++;
        if (p < g_nfriends) g_friend_team[p] = t;        // (Nov 23: each friend's rating counted on their team)
    }
    for (int t = 0; t < nteams; t++) want[t] = size - g_humans[t] > 0 ? size - g_humans[t] : 0;
    hb_roster old = r;
    uint32_t& rng = pool_rng();
    g_balance_note[0] = 0;
    memset(pinned, 0, HB_ROSTER_MAX);
    r.n = 0; r.teams = nteams;
    auto seat = [&](const char* name, int team, const hb_bot* was) {
        hb_bot& b = r.bot[r.n];
        memset(&b, 0, sizeof b);
        strcpy_s(b.name, name);
        b.team = (uint8_t)team;
        b.tier = (uint8_t)(was ? was->tier : roster_difficulty_tier(difficulty, r.n));
        b.style = (uint8_t)(was ? was->style : HB_STYLE_ANY);
        int t, st;
        if (name[0] && bot_pool_saved_of(name, &t, &st)) { b.tier = (uint8_t)t; b.style = (uint8_t)st; }
        have[team]++;
        return r.n++;
    };
    auto in_party = [&](const char* name) {
        for (int p = 0; p < nparty; p++) if (party[p][0] && !_stricmp(party[p], name)) return true;
        return false;
    };
    for (int p = 0; p < nparty && have[party_team] < want[party_team]; p++) {   // the party, pinned
        if (!party[p][0] || name_taken(r, party[p], -1)) continue;
        const hb_bot* was = nullptr;
        for (int i = 0; i < old.n; i++) if (!_stricmp(old.bot[i].name, party[p])) was = &old.bot[i];
        pinned[seat(party[p], party_team, was)] = 1;
    }
    // the last lobby's others: a clan stays or goes together
    std::vector<uint8_t> done(old.n, 0);
    for (int i = 0; i < old.n; i++) {
        if (done[i] || !old.bot[i].name[0] || in_party(old.bot[i].name)) continue;
        const char* c = profile_clan_of(old.bot[i].name);
        std::vector<int> group;
        for (int k = i; k < old.n; k++)
            if (!done[k] && !in_party(old.bot[k].name) && (k == i || (c[0] && !_stricmp(profile_clan_of(old.bot[k].name), c))))
                group.push_back(k);
        for (int k : group) done[k] = 1;
        if (rint(rng, 100) >= keep_pct) continue;
        for (int k : group) {
            const hb_bot& b = old.bot[k];
            if (name_taken(r, b.name, -1)) continue;
            int t = b.team < nteams ? b.team : other;
            for (int u = 0; u < nteams && have[t] >= want[t]; u++) if (u != t && have[u] < want[u]) t = u;   // (full: another)
            if (have[t] >= want[t]) break;
            seat(b.name, t, &b);
        }
    }
    int kept = r.n;
    for (int k = 0; k < nteams; k++) {                  // the seats left, empty, each team's (the person's first)
        int t = k == 0 ? party_team : k <= party_team ? k - 1 : k;
        while (have[t] < want[t] && r.n < HB_ROSTER_MAX) seat("", t, nullptr);
    }
    char clan[16] = "";
    int pull = 0, filled = 0;
    std::unordered_set<std::string> rolled;
    for (int i = kept; i < r.n; i++) {
        if (pull > 0) {
            const char* mate = pool_clanmate(r, i, clan);
            if (mate && pool_fits(r, i, mate)) { pool_take_name(r, i, mate); filled++; pull--; continue; }
            pull = 0;
        }
        if (pool_take(r, i, true)) {
            filled++;
            const char* c = profile_clan_of(r.bot[i].name);
            if (c[0] && rolled.insert(pool_key(c)).second && rint(rng, 100) < 85) {
                int got = 0;
                for (int k = 0; k <= i; k++) got += _stricmp(profile_clan_of(r.bot[k].name), c) == 0;
                strcpy_s(clan, c);
                pull = party_cap(r) - got;
            }
        } else roster_name_own(r, i, (uint32_t)GetTickCount() + 7919u * (uint32_t)i);
    }
    roster_point_balance(r, g_humans, rng, pinned);
    for (int i = 0; i < r.n; i++) sr_note_tier(r.bot[i].name, r.bot[i].tier);   // (Nov 23: rated at it after the match)
    bot_pool_save();
    return filled;
}

// (custom, Nov 16, Project Noble's invites) the pool's bots, each once, in the file's order
int bot_pool_names(char (*out)[16], int cap) {
    bot_pool_load(g_pool_dir);
    std::unordered_set<std::string> seen;
    int n = 0;
    for (const std::string& s : g_pool) {
        if (n >= cap) break;
        if (!seen.insert(pool_key(s.c_str())).second) continue;
        strcpy_s(out[n++], s.c_str());
    }
    return n;
}

// (custom, Nov 16) a picture as RGBA (PNG or JPEG, Windows' decoder), malloc'd (free it); nullptr when unreadable
unsigned char* hb_image_rgba(const wchar_t* path, int* w, int* h) { return png_rgba(path, w, h); }

void roster_name(hb_roster& r, int i, uint32_t seed) {
    if (hb_matchmaking && !hb_panel_firefight && pool_take(r, i)) return;
    roster_name_own(r, i, seed);
}

// a name not from the pool: a free one of the 15 profiles, else made up
static void roster_name_own(hb_roster& r, int i, uint32_t seed) {
    uint32_t s = seed | 1;
    char n[64];
    std::vector<int> free_prof;
    for (int k = 0; k < g_nprof; k++)
        if (!name_taken(r, g_prof[k], i) && _stricmp(r.bot[i].name, g_prof[k]) != 0) free_prof.push_back(k);
    int nfree = (int)free_prof.size();
    if (nfree) { strcpy_s(r.bot[i].name, g_prof[free_prof[rint(s, nfree)]]); return; }
    for (int tries = 0; tries < 200; tries++) {
        made_name(n, sizeof n, s);
        if (!name_taken(r, n, i)) break;
    }
    strcpy_s(r.bot[i].name, n);
}

// ------------------------------------------------------------------ roster operations
int roster_on_team(const hb_roster& r, int team) {
    int c = 0;
    for (int i = 0; i < r.n; i++) c += r.bot[i].team == team;
    return c;
}

bool roster_add(hb_roster& r, int team, int tier, int style, uint32_t seed) {
    if (r.n >= roster_cap()) return false;
    hb_bot& b = r.bot[r.n];
    b.team = (uint8_t)team; b.tier = (uint8_t)tier;
    b.style = (uint8_t)(hb_style_fits(tier, style) ? style : HB_STYLE_ANY);   // (custom, Nov 14: no Demon Wheelman)
    r.n++;
    roster_name(r, r.n - 1, seed);
    if (team + 1 > r.teams) r.teams = team + 1;
    return true;
}

void roster_remove(hb_roster& r, int i) {
    if (i < 0 || i >= r.n) return;
    for (int k = i; k < r.n - 1; k++) r.bot[k] = r.bot[k + 1];
    r.n--;
}

// Mixed difficulty deals Heroic, Normal, Legendary, Easy in turn (tools/play.py's old default). (Custom, Nov 10: and
// Demon and Blind, the owner: "Demon, and blind aren't apart of that selection". Dealt a bot at a time team by team,
// so the six go in pairs of near ranks, the stronger of each pair to alternate teams: Normal / Easy, Heroic /
// Legendary, Demon / Blind. Red then gets Normal, Heroic, Demon and blue Easy, Legendary, Blind; the first four
// bots are the old four. Not Scaling: it is a match-long climb of its own)
int roster_mixed_tier(int k) {
    static const int M[6] = { 1, 0, 2, 3, HB_TIER_DEMON, HB_TIER_BLIND };
    return M[k % 6];
}
static int mixed_tier(int k) { return roster_mixed_tier(k); }

void roster_fill(hb_roster& r, int teams, int per_team, int tier, int style, uint32_t seed) {
    uint32_t s = seed | 1;
    r.n = 0;
    r.teams = hb_panel_firefight ? 1 : teams < 2 ? 2 : teams > HB_TEAMS_MAX ? HB_TEAMS_MAX : teams;
    for (int k = 0; k < per_team && r.n < roster_cap(); k++)          // team by team, a row at a time:
        for (int t = 0; t < r.teams && r.n < roster_cap(); t++)       // the cap cuts every team evenly
            roster_add(r, t, roster_difficulty_tier((uint32_t)tier, r.n), style, rnd(s));
}

void roster_balance(hb_roster& r) {
    g_balance_note[0] = 0;
    if (!hb_panel_firefight) {
        // (custom, Nov 16) the owner: the teams "always remained balanced", clans "trump team balance". The sizes even
        // with the people counted (the last match's, bot_pool_humans.txt): each bot in turn to the team with the fewest
        // players so far; the teams with too many give their last bots to the ones short
        int nt = pool_teams(r), want[HB_TEAMS_MAX] = {}, have[HB_TEAMS_MAX] = {};
        for (int k = 0; k < r.n; k++) {
            int to = 0;
            for (int t = 1; t < nt; t++) if (g_humans[t] + want[t] < g_humans[to] + want[to]) to = t;
            want[to]++;
        }
        for (int i = 0; i < r.n; i++) if (r.bot[i].team < nt) have[r.bot[i].team]++; else { r.bot[i].team = 0; have[0]++; }
        for (int i = r.n - 1; i >= 0; i--) {
            int t = r.bot[i].team;
            if (have[t] <= want[t]) continue;
            for (int u = 0; u < nt; u++) if (have[u] < want[u]) { r.bot[i].team = (uint8_t)u; have[t]--; have[u]++; break; }
        }
        // a clan too big for any team (a lobby made by hand): with Bot Matchmaking on, its last bots swapped for the next
        // pool bots that fit (roster_point_balance splits what is left and says so)
        for (int guard = 0; hb_matchmaking && guard < HB_ROSTER_MAX; guard++) {
            if (parties_fit(seated_parties(r, -1, nullptr), team_seats(r))) break;
            std::unordered_map<std::string, int> n;
            std::string big;
            for (int i = 0; i < r.n; i++) {
                const char* c = profile_clan_of(r.bot[i].name);
                if (c[0] && ++n[pool_key(c)] > (big.empty() ? 0 : n[big])) big = pool_key(c);
            }
            int seat = -1;
            for (int i = 0; i < r.n; i++) if (pool_key(profile_clan_of(r.bot[i].name)) == big) seat = i;
            if (seat < 0) break;
            char was[16];
            strcpy_s(was, r.bot[seat].name);
            r.bot[seat].name[0] = 0;
            if (!pool_take(r, seat, true)) { strcpy_s(r.bot[seat].name, was); break; }
            sprintf_s(g_balance_note, "[%s] had more bots than fit on one team: %s swapped for %s.",
                      profile_clan_of(was), was, r.bot[seat].name);
        }
        roster_point_balance(r, g_humans, pool_rng());
        return;
    }
    // teams with the most bots give their last bots to the ones with the fewest, until within one
    for (int guard = 0; guard < 64; guard++) {
        int hi = 0, lo = 0;
        for (int t = 0; t < r.teams; t++) {
            if (roster_on_team(r, t) > roster_on_team(r, hi)) hi = t;
            if (roster_on_team(r, t) < roster_on_team(r, lo)) lo = t;
        }
        if (roster_on_team(r, hi) - roster_on_team(r, lo) <= 1) break;
        for (int i = r.n - 1; i >= 0; i--)
            if (r.bot[i].team == hi) { r.bot[i].team = (uint8_t)lo; break; }
    }
}

void roster_shuffle(hb_roster& r, uint32_t seed) {
    // new teams for everyone, the team sizes kept
    uint32_t s = seed | 1;
    for (int i = r.n - 1; i > 0; i--) {
        int j = rint(s, i + 1);
        uint8_t t = r.bot[i].team; r.bot[i].team = r.bot[j].team; r.bot[j].team = t;
    }
}

void roster_rename_all(hb_roster& r, uint32_t seed) {
    uint32_t s = seed | 1;
    for (int i = 0; i < r.n; i++) r.bot[i].name[0] = 0;
    for (int i = 0; i < r.n; i++) roster_name(r, i, rnd(s));
}

// ------------------------------------------------------------------ look
namespace ui {
const ImU32 BG = IM_COL32(7, 15, 23, 246), SURF = IM_COL32(12, 25, 37, 255), SURF2 = IM_COL32(18, 37, 54, 255),
            HOVER = IM_COL32(22, 46, 66, 255), LINE = IM_COL32(38, 70, 95, 255), ACCENT = IM_COL32(110, 200, 255, 255),
            TEXT = IM_COL32(226, 236, 245, 255), TEXT2 = IM_COL32(152, 177, 197, 255), TEXT3 = IM_COL32(112, 138, 156, 255),
            GOLD = IM_COL32(255, 201, 77, 255), DANGER = IM_COL32(255, 107, 94, 255),
            FOCUS = TEXT;     // the keyboard's place (and the pointer's: a swatch's hover): gold is changed / current
                              // and the accent selected / on, so neither is focus (one meaning a colour)
static float s = 1.0f;                                   // px per 1080p px
static ImFont* font;
inline float px(float v) { return v * s; }
inline ImVec4 v4(ImU32 c) { return ImGui::ColorConvertU32ToFloat4(c); }
inline ImU32 alpha(ImU32 c, float a) { return (c & 0x00FFFFFF) | ((ImU32)(((c >> 24) & 0xFF) * a) << 24); }
enum Size { TITLE, BODY, SMALL };
inline float size(Size z) { return z == TITLE ? px(34) : z == BODY ? px(21) : px(18); }
inline void push(Size z) { ImGui::PushFont(font, size(z)); }
inline void pop() { ImGui::PopFont(); }

// a label in capitals, small and quiet: what a group of controls is
void caption(const char* t) {
    push(SMALL);
    char up[96]; size_t k = 0;
    for (; t[k] && k < sizeof up - 1; k++) up[k] = (char)toupper((unsigned char)t[k]);
    up[k] = 0;
    ImGui::PushStyleColor(ImGuiCol_Text, v4(TEXT2));
    ImGui::TextUnformatted(up);
    ImGui::PopStyleColor();
    pop();
}

void muted(const char* t, bool wrap = true) {
    push(SMALL);
    ImGui::PushStyleColor(ImGuiCol_Text, v4(TEXT2));
    if (wrap) ImGui::TextWrapped("%s", t);                   // at an outer PushTextWrapPos if one is set
    else ImGui::TextUnformatted(t);
    ImGui::PopStyleColor();
    pop();
}

enum Kind { PRIMARY, OUTLINE, SECONDARY, GHOST, DANGER_K };
// flat buttons: one filled primary per view, an accent outline for the main tool, quiet secondary
// ones, text-only ghosts, red text for destructive ones
bool button(const char* label, Kind k = SECONDARY, ImVec2 size_ = ImVec2(0, 0), bool small = false) {
    ImVec4 bg = k == PRIMARY ? v4(ACCENT) : k == SECONDARY ? v4(SURF2) : k == OUTLINE ? v4(alpha(ACCENT, 0.08f)) : ImVec4(0, 0, 0, 0);
    ImVec4 hv = k == PRIMARY ? v4(IM_COL32(150, 218, 255, 255)) : k == DANGER_K ? v4(alpha(DANGER, 0.14f))
              : k == OUTLINE ? v4(alpha(ACCENT, 0.2f)) : v4(HOVER);
    ImVec4 tx = k == PRIMARY ? v4(IM_COL32(6, 18, 28, 255)) : k == DANGER_K ? v4(DANGER) : k == GHOST || k == OUTLINE ? v4(ACCENT) : v4(TEXT);
    ImGui::PushStyleColor(ImGuiCol_Button, bg);
    ImGui::PushStyleColor(ImGuiCol_ButtonHovered, hv);
    ImGui::PushStyleColor(ImGuiCol_ButtonActive, hv);
    ImGui::PushStyleColor(ImGuiCol_Text, tx);
    ImGui::PushStyleColor(ImGuiCol_Border, k == OUTLINE ? v4(alpha(ACCENT, 0.8f)) : k == SECONDARY ? v4(LINE) : ImVec4(0, 0, 0, 0));
    ImGui::PushStyleVar(ImGuiStyleVar_FrameBorderSize, k == OUTLINE || k == SECONDARY ? 1.0f : 0.0f);
    if (small) ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(px(10), px(5)));
    push(small ? SMALL : BODY);
    bool r = ImGui::Button(label, size_);
    pop();
    if (small) ImGui::PopStyleVar();
    ImGui::PopStyleVar();
    ImGui::PopStyleColor(5);
    return r;
}

// a row of joined options; the chosen one filled with `col`
bool segmented(const char* id, const char* const* labels, int n, int* v, float width, const ImU32* cols = nullptr, int disabled_from = 99) {
    bool changed = false;
    float w = (width - (n - 1) * px(2)) / n;
    ImGui::PushID(id);
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(px(2), px(2)));
    for (int i = 0; i < n; i++) {
        if (i) ImGui::SameLine();
        bool on = *v == i;
        ImU32 c = cols ? cols[i] : ACCENT;
        ImGui::PushStyleColor(ImGuiCol_Button, on ? v4(alpha(c, 0.28f)) : v4(SURF2));
        ImGui::PushStyleColor(ImGuiCol_ButtonHovered, on ? v4(alpha(c, 0.36f)) : v4(HOVER));
        ImGui::PushStyleColor(ImGuiCol_ButtonActive, v4(alpha(c, 0.45f)));
        ImGui::PushStyleColor(ImGuiCol_Text, on ? v4(TEXT) : v4(TEXT2));
        ImGui::PushStyleColor(ImGuiCol_Border, on ? v4(c) : v4(LINE));
        ImGui::PushStyleVar(ImGuiStyleVar_FrameBorderSize, 1.0f);
        ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(px(4), px(6)));   // the label gets the width
        ImGui::BeginDisabled(i >= disabled_from);
        push(SMALL);
        ImGui::PushID(i);
        if (ImGui::Button(labels[i], ImVec2(w, px(36)))) { *v = i; changed = true; }
        ImGui::PopID();
        pop();
        ImGui::EndDisabled();
        ImGui::PopStyleVar(2);
        ImGui::PopStyleColor(5);
    }
    ImGui::PopStyleVar();
    ImGui::PopID();
    return changed;
}

// [-] value [+]
bool stepper(const char* id, int* v, int lo, int hi, const char* unit, int step = 1, float bh = 36, float bw = 150) {
    bool c = false;                                      // (bh, bw: its height and the value's width, 1080p px)
    ImGui::PushID(id);
    ImGui::BeginDisabled(*v <= lo);
    if (button("-", SECONDARY, ImVec2(px(bh + 4), px(bh)))) { *v = *v - step < lo ? lo : *v - step; c = true; }
    ImGui::EndDisabled();
    ImGui::SameLine();
    char t[48]; sprintf_s(t, unit[0] == '%' ? "%d%s" : "%d %s", *v, unit);
    push(bh < 36 ? SMALL : BODY);
    float tw = ImGui::CalcTextSize(t).x, box = px(bw);
    ImVec2 p = ImGui::GetCursorScreenPos();
    ImGui::GetWindowDrawList()->AddText(ImVec2(p.x + (box - tw) * 0.5f, p.y + (px(bh) - ImGui::GetFontSize()) * 0.5f), TEXT, t);
    pop();
    ImGui::Dummy(ImVec2(box, px(bh)));
    ImGui::SameLine();
    ImGui::BeginDisabled(*v >= hi);
    if (button("+", SECONDARY, ImVec2(px(bh + 4), px(bh)))) { *v = *v + step > hi ? hi : *v + step; c = true; }
    ImGui::EndDisabled();
    ImGui::PopID();
    return c;
}

// the last item has the keyboard's focus and a key put it there (not a click): its focus ring shows
static bool focus_shown() { return ImGui::IsItemFocused() && ImGui::GetCurrentContext()->NavCursorVisible; }

// a control drawn by hand: an invisible button keyboard navigation reaches (InvisibleButton leaves it out unless told),
// with ImGui's focus frame once a key moved the focus there (the keyboard pass)
static bool nav_button(const char* id, ImVec2 size) {
    bool r = ImGui::InvisibleButton(id, size, ImGuiButtonFlags_EnableNav);
    ImGui::RenderNavCursor(ImRect(ImGui::GetItemRectMin(), ImGui::GetItemRectMax()), ImGui::GetItemID());
    return r;
}

// Esc for a dialog, but not the press that shut an open list (keyboard navigation closes the list on it; the dialog
// under it stays: the keyboard pass, Esc in the Backpack list closed the whole editor). g_list_frame: the last frame a
// list (combo) was open
static int g_list_frame = -10;
static int g_game_to = -1;               // the editor's game list: the one Up / Down moves the focus to
static bool esc_pressed() {                              // (Esc, or the pad's B: back one level)
    return (ImGui::IsKeyPressed(ImGuiKey_Escape) || ImGui::IsKeyPressed(ImGuiKey_GamepadFaceRight, false))
           && ImGui::GetFrameCount() - g_list_frame > 1;
}

// an on/off switch with its label left of it
bool toggle(const char* label, uint32_t* v) {
    ImGui::PushID(label);
    push(BODY);
    ImVec2 ts = ImGui::CalcTextSize(label);
    ImVec2 p = ImGui::GetCursorScreenPos();
    float w = px(46), h = px(26), gap = px(12);
    ImVec2 size_(ts.x + gap + w, h > ts.y ? h : ts.y);
    bool clicked = ImGui::InvisibleButton("##t", size_, ImGuiButtonFlags_EnableNav);   // (its own focus ring)
    bool hov = ImGui::IsItemHovered();
    if (clicked) *v = !*v;
    ImDrawList* dl = ImGui::GetWindowDrawList();
    auto C = [](ImU32 c) { return ImGui::GetColorU32(c); };          // dims with BeginDisabled (style alpha)
    dl->AddText(ImVec2(p.x, p.y + (size_.y - ts.y) * 0.5f), C(*v ? TEXT : TEXT2), label);
    ImVec2 a(p.x + ts.x + gap, p.y + (size_.y - h) * 0.5f), b(a.x + w, a.y + h);
    dl->AddRectFilled(a, b, C(*v ? alpha(ACCENT, hov ? 1.0f : 0.85f) : (hov ? HOVER : SURF2)), h * 0.5f);
    dl->AddRect(a, b, C(*v ? ACCENT : LINE), h * 0.5f);
    float kx = *v ? b.x - h * 0.5f : a.x + h * 0.5f;
    dl->AddCircleFilled(ImVec2(kx, a.y + h * 0.5f), h * 0.36f, C(*v ? IM_COL32(6, 18, 28, 255) : TEXT2));
    if (focus_shown()) dl->AddRect(ImVec2(a.x - 3, a.y - 3), ImVec2(b.x + 3, b.y + 3), FOCUS, h * 0.5f + 3, 0, 2.0f);
    pop();
    ImGui::PopID();
    return clicked;
}

// a close / remove cross drawn as lines (a letter x reads as text, not as a control)
bool icon_x(const char* id, float size_, const char* tip) {
    ImVec2 p = ImGui::GetCursorScreenPos();
    bool r = nav_button(id, ImVec2(size_, size_));
    bool hov = ImGui::IsItemHovered();
    ImDrawList* dl = ImGui::GetWindowDrawList();
    if (hov) dl->AddRectFilled(p, ImVec2(p.x + size_, p.y + size_), HOVER, px(2));
    float m = size_ * 0.32f;
    ImU32 c = hov ? TEXT : TEXT2;
    dl->AddLine(ImVec2(p.x + m, p.y + m), ImVec2(p.x + size_ - m, p.y + size_ - m), c, px(2));
    dl->AddLine(ImVec2(p.x + size_ - m, p.y + m), ImVec2(p.x + m, p.y + size_ - m), c, px(2));
    if (hov && tip) ImGui::SetTooltip("%s", tip);
    return r;
}

// difficulty as rank chevrons: one (Easy) to four (Legendary), five (Demon); Scaling, no rank: a gauge (its needle
// moves both ways)
void chevrons(ImDrawList* dl, ImVec2 c, int tier, float scale_ = 1.0f) {
    float w = px(9) * scale_, h = px(5) * scale_, gap = px(5) * scale_;
    if (tier == 4) {
        ImVec2 o(c.x, c.y + px(4) * scale_);
        dl->PathArcTo(o, w, 3.14159f, 6.28318f, 16);
        dl->PathStroke(TIER_COL[4], 0, px(2.2f) * scale_);
        dl->AddLine(o, ImVec2(o.x + w * 0.45f, o.y - w * 0.75f), TIER_COL[4], px(2.2f) * scale_);
        dl->AddCircleFilled(o, px(2.2f) * scale_, TIER_COL[4]);
        return;
    }
    int n = tier == HB_TIER_DEMON || tier == HB_TIER_MYTHIC || tier == HB_TIER_NOBLE || tier == HB_TIER_EXPERIMENTAL ? 5 : tier == HB_TIER_BLIND ? 4
          : tier == HB_TIER_TACTICIAN ? 3 : tier + 1;
    // (Blind: Legendary's four, violet; Tactician: Heroic's three, teal; Mythic: Demon's five, rose; Noble: five, gold)
    float top = c.y - (n - 1) * gap * 0.5f;
    for (int k = 0; k < n; k++) {
        float y = top + k * gap;
        ImVec2 pts[3] = { ImVec2(c.x - w, y - h * 0.5f), ImVec2(c.x, y + h * 0.5f), ImVec2(c.x + w, y - h * 0.5f) };
        dl->AddPolyline(pts, 3, TIER_COL[tier], 0, px(2.2f) * scale_);
    }
}

void line(float pad = 12) {
    ImVec2 p = ImGui::GetCursorScreenPos();
    ImGui::GetWindowDrawList()->AddLine(ImVec2(p.x, p.y + px(pad) * 0.5f), ImVec2(p.x + ImGui::GetContentRegionAvail().x, p.y + px(pad) * 0.5f), LINE);
    ImGui::Dummy(ImVec2(0, px(pad)));
}
}  // namespace ui

// ------------------------------------------------------------------ the panel
static int g_sel = -1;                 // the selected bot
static char g_edit_pending[16];        // (custom, Nov 11) the inspector's "Edit look": this bot's editor, on Settings
static bool g_goto_settings = false;
static uint32_t g_seed = 0x9E3779B9;
static int qs_teams = 2, qs_per = 4, qs_tier = 3, qs_style = HB_STYLE_ANY;

static uint32_t seed() { g_seed = g_seed * 1664525u + 1013904223u + (uint32_t)(ImGui::GetTime() * 1000.0); return g_seed | 1; }
static const char* g_open_popup;       // native/panel_preview.cpp: a state to draw (a popup open, a bot picked)

void bots_panel_debug(int select, const char* popup) { g_sel = select; g_open_popup = popup; }

static void move_bot(hb_roster& r, int i, int team) {
    if (i < 0 || i >= r.n || team < 0 || team >= HB_TEAMS_MAX) return;
    r.bot[i].team = (uint8_t)team;
    if (team + 1 > r.teams) r.teams = team + 1;
}

static void bot_row(bots_panel_env& e, int i, float w, bool& changed) {
    using namespace ui;
    hb_roster& r = *e.roster;
    hb_bot& b = r.bot[i];
    ImGui::PushID(i);
    ImVec2 p = ImGui::GetCursorScreenPos();
    float h = px(40);
    bool sel = g_sel == i;
    ImGui::PushStyleColor(ImGuiCol_Header, v4(SURF2));
    ImGui::PushStyleColor(ImGuiCol_HeaderHovered, v4(HOVER));
    ImGui::PushStyleColor(ImGuiCol_HeaderActive, v4(HOVER));
    if (ImGui::Selectable("##row", sel, ImGuiSelectableFlags_AllowOverlap, ImVec2(w, h))) g_sel = i;
    ImGui::PopStyleColor(3);
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip) && !ImGui::IsMouseDragging(0))
        ImGui::SetTooltip("%s, %s. Drag to another team to move.", TIER_NAME[b.tier < HB_TIERS ? b.tier : 3],
                          b.style < HB_STYLES ?STYLE_NAME[b.style] : "");
    if (ImGui::BeginDragDropSource()) {                       // drag onto another team to move it
        ImGui::SetDragDropPayload("HB_BOT", &i, sizeof i);
        push(BODY);
        ImGui::TextUnformatted(b.name);
        pop();
        muted("Drop on a team", false);
        ImGui::EndDragDropSource();
    }
    if (ImGui::BeginPopupContextItem("row")) {               // right-click: the same actions by menu
        g_sel = i;
        push(BODY);
        if (!hb_panel_firefight && ImGui::BeginMenu("Move to")) {   // (Firefight: one team)
            for (int t = 0; t < roster_max_teams(e.title); t++) {
                ImGui::PushStyleColor(ImGuiCol_Text, v4(TEAM_COL[t]));
                if (ImGui::MenuItem(TEAM_NAME[t], nullptr, b.team == t)) { move_bot(r, i, t); changed = true; }
                ImGui::PopStyleColor();
            }
            ImGui::EndMenu();
        }
        if (ImGui::MenuItem("Duplicate", "Ctrl+D", false, r.n < roster_cap())) {
            roster_add(r, b.team, b.tier, b.style, seed()); changed = true;
        }
        ImGui::Separator();
        ImGui::PushStyleColor(ImGuiCol_Text, v4(DANGER));
        if (ImGui::MenuItem("Remove", "Del")) { roster_remove(r, i); g_sel = -1; changed = true; }
        ImGui::PopStyleColor();
        pop();
        ImGui::EndPopup();
    }
    if (i < r.n) {                                           // (still there after the menu)
        ImDrawList* dl = ImGui::GetWindowDrawList();
        if (sel) dl->AddRectFilled(p, ImVec2(p.x + px(3), p.y + h), GOLD);
        chevrons(dl, ImVec2(p.x + px(22), p.y + h * 0.5f), b.tier < HB_TIERS ? b.tier : 3);
        // the name, then its play style on the right when both fit; a long name is cut with "..."
        // and the style moves to the tooltip (narrow cards at eight teams, 15-character names)
        const char* st = b.style < HB_STYLE_ANY ? STYLE_NAME[b.style] : "";
        push(SMALL);
        float sw = *st ? ImGui::CalcTextSize(st).x : 0.0f;
        pop();
        push(BODY);
        float name_x = p.x + px(42), right = p.x + w - px(12);
        float nw = ImGui::CalcTextSize(b.name).x;
        bool show_style = *st && name_x + nw + px(14) + sw <= right;
        float room = right - name_x;
        char shown[24];
        strcpy_s(shown, b.name);
        if (nw > room) {
            size_t k = strlen(shown);
            while (k > 1) {
                shown[--k] = 0;
                char t[24]; sprintf_s(t, "%s...", shown);
                if (ImGui::CalcTextSize(t).x <= room) { strcpy_s(shown, t); break; }
            }
        }
        dl->AddText(ImVec2(name_x, p.y + (h - ImGui::GetFontSize()) * 0.5f), sel ? TEXT : IM_COL32(205, 220, 232, 255), shown);
        pop();
        if (show_style) {
            push(SMALL);
            dl->AddText(ImVec2(right - sw, p.y + (h - ImGui::GetFontSize()) * 0.5f), TEXT3, st);
            pop();
        }
    }
    ImGui::PopID();
}

static void team_card(bots_panel_env& e, int t, ImVec2 size, bool& changed) {
    using namespace ui;
    hb_roster& r = *e.roster;
    ImGui::PushID(t);
    ImVec2 p = ImGui::GetCursorScreenPos();
    ImDrawList* dl = ImGui::GetWindowDrawList();
    dl->AddRectFilled(p, ImVec2(p.x + size.x, p.y + size.y), SURF);
    dl->AddRect(p, ImVec2(p.x + size.x, p.y + size.y), LINE);
    dl->AddRectFilled(p, ImVec2(p.x + size.x, p.y + px(4)), hb_panel_firefight ? ACCENT : TEAM_COL[t]);   // (Firefight: your side, not Red)
    bool folded = t >= roster_max_teams(e.title);            // Halo: CE: green and up play as red / blue
    // header: name, count, remove (the last team, when empty)
    push(BODY);
    char head[48]; sprintf_s(head, "%s", hb_panel_firefight ? "Your team" : TEAM_NAME[t]);
    for (char* c = head; *c; c++) *c = (char)toupper((unsigned char)*c);
    dl->AddText(ImVec2(p.x + px(14), p.y + px(14)), hb_panel_firefight ? ACCENT : TEAM_COL[t], head);
    pop();
    int n = roster_on_team(r, t);
    push(SMALL);
    char cnt[48]; sprintf_s(cnt, n == 1 ? "1 bot" : "%d bots", n);
    // (custom, Nov 13) Bot Matchmaking deals the teams by points: each team's total, its people counted (Nov 23: by
    // skill rating, the team's total)
    if (hb_matchmaking && !hb_panel_firefight) {
        int h = bot_pool_humans(t);
        char more[48];
        if (h) sprintf_s(more, h == 1 ? " + you, rating %d" : " + %d people, rating %d", h == 1 ? roster_team_points(r, t) : h,
                         roster_team_points(r, t));
        else sprintf_s(more, ", rating %d", roster_team_points(r, t));
        strcat_s(cnt, more);
    }
    float cw = ImGui::CalcTextSize(cnt).x;
    bool removable = t == r.teams - 1 && t >= 2 && n == 0;
    dl->AddText(ImVec2(p.x + size.x - cw - px(removable ? 46.0f : 14.0f), p.y + px(16)), TEXT2, cnt);
    if (folded) {
        char f[48]; sprintf_s(f, "plays as %s in Halo: CE", TEAM_NAME[t % 2]);
        dl->AddText(ImVec2(p.x + px(14), p.y + px(40)), TEXT3, f);
    }
    pop();
    if (removable) {
        ImGui::SetCursorScreenPos(ImVec2(p.x + size.x - px(40), p.y + px(10)));
        if (icon_x("rm", px(30), "Remove this team")) { r.teams--; changed = true; }
    }
    // the bots, scrolling inside the card if they do not fit
    float top = px(folded ? 64.0f : 48.0f), add_h = px(40);
    ImGui::SetCursorScreenPos(ImVec2(p.x + px(1), p.y + top));
    ImGui::PushStyleColor(ImGuiCol_ChildBg, ImVec4(0, 0, 0, 0));
    ImGui::BeginChild("bots", ImVec2(size.x - px(2), size.y - top - add_h - px(8)), ImGuiChildFlags_NavFlattened);   // (Tab goes on into it)
    float w = ImGui::GetContentRegionAvail().x;
    for (int i = 0; i < r.n; i++)
        if (r.bot[i].team == t) bot_row(e, i, w, changed);
    if (n == 0) {
        ImGui::Dummy(ImVec2(0, px(6)));
        ImGui::Indent(px(14));
        muted("No bots. Drag one here or add one.");
        ImGui::Unindent(px(14));
    }
    ImGui::EndChild();
    ImGui::PopStyleColor();
    // the whole card takes a dropped bot
    ImGui::SetCursorScreenPos(p);
    ImGui::InvisibleButton("drop", ImVec2(size.x, size.y - add_h - px(8)));
    if (ImGui::BeginDragDropTarget()) {
        if (const ImGuiPayload* pl = ImGui::AcceptDragDropPayload("HB_BOT")) { move_bot(r, *(const int*)pl->Data, t); changed = true; }
        ImGui::EndDragDropTarget();
    }
    ImGui::SetCursorScreenPos(ImVec2(p.x + px(8), p.y + size.y - add_h - px(4)));
    ImGui::BeginDisabled(r.n >= roster_cap());
    char add[32]; sprintf_s(add, "+  Add bot##add%d", t);
    if (button(add, GHOST, ImVec2(size.x - px(16), add_h), true)) {
        int tier = roster_difficulty_tier(*e.difficulty, r.n);
        if (roster_add(r, t, tier, HB_STYLE_ANY, seed())) { g_sel = r.n - 1; changed = true; }
    }
    ImGui::EndDisabled();
    ImGui::SetCursorScreenPos(ImVec2(p.x, p.y + size.y));
    ImGui::PopID();
}

static void add_team_card(bots_panel_env& e, ImVec2 size, bool& changed) {
    using namespace ui;
    ImVec2 p = ImGui::GetCursorScreenPos();
    bool hov = ImGui::IsMouseHoveringRect(p, ImVec2(p.x + size.x, p.y + size.y));
    ImDrawList* dl = ImGui::GetWindowDrawList();
    for (float x = p.x; x < p.x + size.x; x += px(10)) {     // dashed outline: a slot, not a team
        dl->AddLine(ImVec2(x, p.y), ImVec2(x + px(5) < p.x + size.x ? x + px(5) : p.x + size.x, p.y), hov ? ACCENT : LINE);
        dl->AddLine(ImVec2(x, p.y + size.y), ImVec2(x + px(5) < p.x + size.x ? x + px(5) : p.x + size.x, p.y + size.y), hov ? ACCENT : LINE);
    }
    for (float y = p.y; y < p.y + size.y; y += px(10)) {
        dl->AddLine(ImVec2(p.x, y), ImVec2(p.x, y + px(5) < p.y + size.y ? y + px(5) : p.y + size.y), hov ? ACCENT : LINE);
        dl->AddLine(ImVec2(p.x + size.x, y), ImVec2(p.x + size.x, y + px(5) < p.y + size.y ? y + px(5) : p.y + size.y), hov ? ACCENT : LINE);
    }
    hb_roster& r = *e.roster;
    push(BODY);
    char t[48]; sprintf_s(t, "+  Add %s team", TEAM_NAME[r.teams]);
    ImVec2 ts = ImGui::CalcTextSize(t);
    dl->AddText(ImVec2(p.x + (size.x - ts.x) * 0.5f, p.y + (size.y - ts.y) * 0.5f), hov ? ACCENT : TEXT2, t);
    pop();
    if (nav_button("addteam", size)) { r.teams++; changed = true; }
}

// one "[n]" block of logs\scaling_view.txt (brain/scaling.py view_lines): his K/D over his last n Scaling games, the
// skill rating from them, what the bots play at and each hand setting's row (brain/scaling.py PARAMS order)
struct scale_view {
    bool ok;
    char used[16], kd[16], skill[16];
    int n;
    char label[16][32], pct[16][16], val[16][24];
};
static void scale_header(const char* key, char* out, size_t cap) {   // a line above the blocks: "lock|1", "profile|x"
    out[0] = 0;
    size_t kl = strlen(key);
    for (const char* p = g_scale_text; *p && *p != '[';) {
        const char* e = strchr(p, '\n');
        size_t len = e ? (size_t)(e - p) : strlen(p);
        if (len > kl && !strncmp(p, key, kl) && p[kl] == '|') { sprintf_s(out, cap, "%.*s", (int)(len - kl - 1), p + kl + 1); return; }
        if (!e) return;
        p = e + 1;
    }
}
static scale_view scale_read(int games) {
    scale_load();
    scale_view v{};
    strcpy_s(v.used, "0"); strcpy_s(v.kd, "-"); strcpy_s(v.skill, "100%");
    char tag[16]; sprintf_s(tag, "[%d]\n", games);
    const char* p = strstr(g_scale_text, tag);
    if (!p) return v;
    v.ok = true;
    for (p += strlen(tag); *p && *p != '[';) {
        const char* e = strchr(p, '\n');
        int len = (int)(e ? e - p : strlen(p));
        char ln[160]; sprintf_s(ln, "%.*s", len < 159 ? len : 159, p);
        char* ctx = nullptr;
        const char* k = strtok_s(ln, "|", &ctx);
        const char* a = strtok_s(nullptr, "|", &ctx);
        const char* b = strtok_s(nullptr, "|", &ctx);
        const char* c = strtok_s(nullptr, "|", &ctx);
        if (k && a) {
            if (!strcmp(k, "used")) strncpy_s(v.used, a, _TRUNCATE);
            else if (!strcmp(k, "kd")) strncpy_s(v.kd, a, _TRUNCATE);
            else if (!strcmp(k, "skill")) strncpy_s(v.skill, a, _TRUNCATE);
            else if (!strcmp(k, "row") && b && c && v.n < 16) {
                strncpy_s(v.label[v.n], a, _TRUNCATE);
                strncpy_s(v.pct[v.n], b, _TRUNCATE);
                strncpy_s(v.val[v.n], c, _TRUNCATE);
                v.n++;
            }
        }
        if (!e) break;
        p = e + 1;
    }
    return v;
}
// the rating's lines, in the hover box and the Advanced tab
static void scale_summary(const scale_view& v, int games, bool rating = true) {   // (rating: its own line)
    using namespace ui;
    char lock[8], prof[32];
    scale_header("lock", lock, sizeof lock);
    scale_header("profile", prof, sizeof prof);
    if (!strcmp(v.used, "0")) ImGui::TextUnformatted("No Scaling games played yet.");
    else ImGui::Text("Your K/D over your last %s of %d games: %s", v.used, games, v.kd);
    if (rating) ImGui::Text("Skill rating: %s%s", v.skill, !strcmp(lock, "1") ? " (locked)" : "");
    if (prof[0] && rating) ImGui::Text("Custom profile: %s", prof);
}
static void scale_tooltip(int n) {
    using namespace ui;
    scale_view v = scale_read(n);
    ImGui::SetNextWindowSize(ImVec2(px(500), 0));
    ImGui::BeginTooltip();
    push(BODY);
    ImGui::TextUnformatted("Scaling");
    pop();
    push(SMALL);
    scale_summary(v, n);
    ImGui::PushStyleColor(ImGuiCol_Text, v4(TEXT2));
    ImGui::TextWrapped("100%% is a skilled human player's baseline; Legendary's hands are about 150%%. Game sense is "
                       "Legendary's up to 150%% and grows past it above.");
    ImGui::PopStyleColor();
    if (v.n && ImGui::BeginTable("scale", 3, ImGuiTableFlags_SizingFixedFit | ImGuiTableFlags_PadOuterX)) {
        for (int i = 0; i < v.n; i++) {
            ImGui::TableNextRow();
            ImGui::TableNextColumn(); ImGui::TextUnformatted(v.label[i]);
            ImGui::TableNextColumn(); ImGui::TextColored(v4(TEXT), "%s", v.pct[i]);
            ImGui::TableNextColumn(); ImGui::TextColored(v4(TEXT2), "%s", v.val[i]);
        }
        ImGui::EndTable();
    }
    pop();
    ImGui::EndTooltip();
}
static void scale_games_setting(bots_panel_env& e, bool& changed) {   // how many of the player's games Scaling averages
    if (!e.scale_games) return;
    ui::caption("Games averaged");
    int g = (int)(*e.scale_games < 1 ? 5 : *e.scale_games > 20 ? 20 : *e.scale_games);
    if (ui::stepper("scalegames", &g, 1, 20, g == 1 ? "game" : "games")) { *e.scale_games = (uint32_t)g; changed = true; }
}

// the footer's difficulty follows the list: one difficulty on every bot shows it, several show Mixed
static void sync_difficulty(bots_panel_env& e) {
    const hb_roster& r = *e.roster;
    if (!r.n) return;
    for (int i = 1; i < r.n; i++)
        if (r.bot[i].tier != r.bot[0].tier) { *e.difficulty = 4; return; }
    *e.difficulty = tier_difficulty(r.bot[0].tier);
}

static void inspector(bots_panel_env& e, bool& changed) {
    using namespace ui;
    hb_roster& r = *e.roster;
    if (g_sel < 0 || g_sel >= r.n) {
        caption("Selected bot");
        ImGui::Dummy(ImVec2(0, px(8)));
        if (hb_panel_firefight) {                            // (Firefight: one team, yours)
            muted("Pick a bot to change its difficulty or play style. Names, clan tags and armor are in Settings.");
            ImGui::Dummy(ImVec2(0, px(12)));
            char ffl[160];                                   // (Reach: 8 players, 7 bots; ODST: 4, 3)
            sprintf_s(ffl, "Firefight holds %d players: you and up to %d bots, all on your team. "
                      "Right-click a bot for more; Del removes the picked one.", ff_bots() + 1, ff_bots());
            muted(ffl);
            return;
        }
        muted("Pick a bot to change its team, difficulty or play style. Names, clan tags and armor are in Settings.");
        ImGui::Dummy(ImVec2(0, px(12)));
        muted("Drag a bot onto another team to move it, or pick it and press Ctrl+Left / Right. "
              "Right-click a bot for more; Del removes the picked one.");
        return;
    }
    hb_bot& b = r.bot[g_sel];
    float W = ImGui::GetContentRegionAvail().x;
    caption("Selected bot");                                 // names and looks belong to the profiles (Settings)
    push(BODY);
    const char* clan = profile_clan_of(b.name);
    if (clan[0]) {
        ImGui::PushStyleColor(ImGuiCol_Text, v4(ACCENT));
        ImGui::Text("[%s]", clan);
        ImGui::PopStyleColor();
        ImGui::SameLine(0, px(8));
    }
    ImGui::TextUnformatted(b.name);
    pop();
    if (hb_matchmaking && !hb_panel_firefight) {             // Bot Matchmaking: what comes back with this bot
        if (bot_pool_saved_of(b.name, nullptr, nullptr)) {
            muted("Saved: this bot comes back with this difficulty and play style.", false);
            if (button("Use defaults##pool", GHOST, ImVec2(0, 0), true)) bot_pool_forget(b.name);
            if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip))
                ImGui::SetTooltip("Forget this bot's saved settings: next time it takes the table's difficulty.");
        } else {
            muted("Changes to difficulty or play style are saved to this bot.", false);
        }
    }
    // (custom, Nov 11) its armor, clan tag and name: the bot editor (Settings), for any bot in the list
    if (button("Edit look and clan tag", OUTLINE, ImVec2(0, 0), true)) {
        strcpy_s(g_edit_pending, b.name);
        g_goto_settings = true;
    }
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip)) ImGui::SetTooltip("Its armor, colours, clan tag and name, saved to this bot");
    ImGui::Dummy(ImVec2(0, px(6)));
    if (!hb_panel_firefight) {                               // (Firefight: every bot on your team, no picker)
    caption("Team");
    int maxt = roster_max_teams(e.title);
    float chip = px(30), gap = px(6);
    for (int t = 0; t < HB_TEAMS_MAX; t++) {
        if (t) ImGui::SameLine(0, gap);
        ImGui::PushID(t);
        ImVec2 p = ImGui::GetCursorScreenPos();
        ImGui::BeginDisabled(t >= maxt);
        if (nav_button("chip", ImVec2(chip, chip)) && b.team != t) { move_bot(r, g_sel, t); changed = true; }
        bool hov = ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled);
        ImGui::EndDisabled();
        ImDrawList* dl = ImGui::GetWindowDrawList();
        dl->AddRectFilled(p, ImVec2(p.x + chip, p.y + chip), t >= maxt ? alpha(TEAM_COL[t], 0.25f) : TEAM_COL[t], px(2));
        if (b.team == t) dl->AddRect(ImVec2(p.x - 3, p.y - 3), ImVec2(p.x + chip + 3, p.y + chip + 3), GOLD, px(3), 0, 2.0f);
        if (hov) ImGui::SetTooltip(t >= maxt ? "%s: Halo: CE has two teams" : "%s", TEAM_NAME[t]);
        ImGui::PopID();
    }
    ImGui::SameLine(0, px(12));                              // the team's name beside its chips
    push(SMALL);
    ImGui::SetCursorPosY(ImGui::GetCursorPosY() + (chip - ImGui::GetFontSize()) * 0.5f);
    ImGui::PushStyleColor(ImGuiCol_Text, v4(TEAM_COL[b.team < HB_TEAMS_MAX ? b.team : 0]));
    ImGui::TextUnformatted(TEAM_NAME[b.team < HB_TEAMS_MAX ? b.team : 0]);
    ImGui::PopStyleColor();
    pop();
    }
    ImGui::Dummy(ImVec2(0, px(2)));
    caption("Difficulty");
    // the four ranks, then Tactician, Blind, Mythic and Demon on a row of their own (the inspector is too narrow for
    // five), then Scaling on its own row (custom, Nov 13: Mythic added; Scaling was the fourth of the second row)
    static const char* OWN_NAME[4] = { "Tactician", "Blind", "Mythic", "Demon" };
    static const ImU32 OWN_COL[4] = { TACT_COL, BLIND_COL, MYTHIC_COL, DEMON_COL };
    static const uint8_t OWN_TIER[4] = { HB_TIER_TACTICIAN, HB_TIER_BLIND, HB_TIER_MYTHIC, HB_TIER_DEMON };
    static const char* SCALE_NAME[1] = { "Scaling" };
    static const ImU32 SCALE_ROW_COL[1] = { SCALE_COL };
    int tier = b.tier < HB_TIERS ? b.tier : 3, rank = tier < 4 ? tier : -1;
    int own = tier == HB_TIER_TACTICIAN ? 0 : tier == HB_TIER_BLIND ? 1 : tier == HB_TIER_MYTHIC ? 2
            : tier == HB_TIER_DEMON ? 3 : -1;
    int scaled = tier == HB_TIER_SCALING ? 0 : -1;
    bool pooled = hb_matchmaking && !hb_panel_firefight;     // (Bot Matchmaking: a change here is saved to this bot)
    if (segmented("tier", TIER_NAME, 4, &rank, W, TIER_COL)) {
        b.tier = (uint8_t)rank; sync_difficulty(e); changed = true;
        if (pooled) bot_pool_remember(b);
    }
    if (segmented("tier_s", OWN_NAME, 4, &own, W, OWN_COL)) {
        b.tier = OWN_TIER[own < 0 ? 0 : own]; sync_difficulty(e); changed = true;
        if (pooled) bot_pool_remember(b);
    }
    if (segmented("tier_sc", SCALE_NAME, 1, &scaled, W, SCALE_ROW_COL)) {
        b.tier = HB_TIER_SCALING; sync_difficulty(e); changed = true;
        if (pooled) bot_pool_remember(b);
    }
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip)) scale_tooltip(e.scale_games ? (int)*e.scale_games : 5);
    // (custom, Nov 20) Noble, the testing difficulty, on a row of its own under Scaling
    // (Dec 3) and Experimental, Noble's base, beside it
    static const char* NOBLE_NAME[2] = { "Noble", "Experimental" };
    static const ImU32 NOBLE_ROW_COL[2] = { NOBLE_COL, EXPER_COL };
    int nobled = tier == HB_TIER_NOBLE ? 0 : tier == HB_TIER_EXPERIMENTAL ? 1 : -1;
    if (segmented("tier_nb", NOBLE_NAME, 2, &nobled, W, NOBLE_ROW_COL)) {
        b.tier = nobled == 1 ? HB_TIER_EXPERIMENTAL : HB_TIER_NOBLE; sync_difficulty(e); changed = true;
        if (pooled) bot_pool_remember(b);
    }
    tier = b.tier < HB_TIERS ? b.tier : 3;
    muted(TIER_ABOUT[tier]);
    if (tier == 4) {
        ImGui::Dummy(ImVec2(0, px(4)));
        scale_games_setting(e, changed);
    }
    ImGui::Dummy(ImVec2(0, px(2)));
    caption("Play style");
    float cw = (W - px(6)) * 0.5f;                           // two columns, the chosen one's line under them
    for (int k = 0; k < HB_STYLES; k++) {
        int st = k == 0 ? HB_STYLE_ANY : k - 1;             // "Any style" first
        if (k % 2) ImGui::SameLine(0, px(6));
        bool on = b.style == st;
        ImGui::PushID(k);
        ImGui::PushStyleColor(ImGuiCol_Button, on ? v4(alpha(ACCENT, 0.16f)) : v4(SURF2));
        ImGui::PushStyleColor(ImGuiCol_ButtonHovered, on ? v4(alpha(ACCENT, 0.24f)) : v4(HOVER));
        ImGui::PushStyleColor(ImGuiCol_ButtonActive, v4(alpha(ACCENT, 0.3f)));
        ImGui::PushStyleColor(ImGuiCol_Text, on ? v4(TEXT) : v4(TEXT2));
        ImGui::PushStyleColor(ImGuiCol_Border, on ? v4(ACCENT) : v4(LINE));
        ImGui::PushStyleVar(ImGuiStyleVar_FrameBorderSize, 1.0f);
        push(SMALL);
        bool fits = hb_style_fits(b.tier, st);                // (custom, Nov 14: no Demon Wheelman)
        ImGui::BeginDisabled(!fits);
        if (ImGui::Button(STYLE_NAME[st], ImVec2(cw, px(32)))) {
            b.style = (uint8_t)st; changed = true;
            if (hb_matchmaking && !hb_panel_firefight) bot_pool_remember(b);
        }
        ImGui::EndDisabled();
        if (!fits && ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled | ImGuiHoveredFlags_ForTooltip))
            ImGui::SetTooltip("Demon never drives a Warthog, Mongoose or Ghost");
        pop();
        ImGui::PopStyleVar();
        ImGui::PopStyleColor(5);
        ImGui::PopID();
    }
    muted(STYLE_ABOUT[b.style < HB_STYLES ?b.style : HB_STYLE_ANY]);
    ImGui::Dummy(ImVec2(0, px(4)));
    ImGui::BeginDisabled(r.n >= roster_cap());
    if (button("Duplicate", SECONDARY, ImVec2((W - px(8)) * 0.5f, 0), true)) {
        roster_add(r, b.team, b.tier, b.style, seed()); g_sel = r.n - 1; changed = true;
    }
    ImGui::EndDisabled();
    ImGui::SameLine(0, px(8));
    if (button("Remove", DANGER_K, ImVec2((W - px(8)) * 0.5f, 0), true)) { roster_remove(r, g_sel); g_sel = -1; changed = true; }
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip)) ImGui::SetTooltip("Del");
}

static void quick_setup(bots_panel_env& e, bool& changed) {
    using namespace ui;
    hb_roster& r = *e.roster;
    ImGui::SetNextWindowSize(ImVec2(px(740), 0));             // (Mythic, Nov 13: 620 -> 680, the 10 difficulty buttons;
                                                             //  Noble, Nov 20: 740, 11)
    if (!ImGui::BeginPopupModal("Quick setup", nullptr, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove))
        return;
    float W = ImGui::GetContentRegionAvail().x;
    push(TITLE);
    ImGui::TextUnformatted("Quick setup");
    pop();
    muted(hb_panel_firefight ? "Makes a new list of bots for Firefight. They all fight on your team."
                             : "Makes a new list of bots. You pick your own team in the lobby.");
    line(16);
    int maxt = roster_max_teams(e.title);
    if (hb_panel_firefight) qs_teams = 1;
    else {
        caption("Teams");
        static const char* TN[7] = { "2", "3", "4", "5", "6", "7", "8" };
        int ti = qs_teams - 2;
        if (segmented("teams", TN, 7, &ti, W, nullptr, maxt - 1)) qs_teams = ti + 2;
        if (maxt == 2) muted("Halo: CE team games have two teams.");
        ImGui::Dummy(ImVec2(0, px(4)));
    }
    caption(hb_panel_firefight ? "Bots" : "Bots on each team");
    int most = hb_panel_firefight ? roster_cap() : roster_cap() / qs_teams;   // (Firefight: one team, yours)
    if (qs_per > most) qs_per = most;
    stepper("per", &qs_per, 1, most, qs_per == 1 ? "bot" : "bots");
    ImGui::Dummy(ImVec2(0, px(4)));
    caption("Difficulty");
    static const char* DN[DIFF_CHOICES] = { "Easy", "Normal", "Heroic", "Tactician", "Legendary", "Blind", "Mythic", "Demon",
                                            "Noble", "Experimental", "Mixed", "Scaling" };   // (DIFF_SHOWN)
    static const ImU32 DC[DIFF_CHOICES] = { TIER_COL[0], TIER_COL[1], TIER_COL[2], TACT_COL, TIER_COL[3], BLIND_COL,
                                            MYTHIC_COL, DEMON_COL, NOBLE_COL, EXPER_COL, ACCENT, SCALE_COL };
    int qslot = difficulty_slot((uint32_t)qs_tier);
    if (segmented("qtier", DN, DIFF_CHOICES, &qslot, W, DC)) qs_tier = (int)DIFF_SHOWN[qslot];
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip)) scale_tooltip(e.scale_games ? (int)*e.scale_games : 5);
    muted(qs_tier < 4 ? TIER_ABOUT[qs_tier] : qs_tier == 4 ? "A mix of Easy to Demon and Blind, like a real lobby."
          : qs_tier == 6 ? DEMON_ABOUT : qs_tier == 7 ? BLIND_ABOUT : qs_tier == 8 ? TACT_ABOUT
          : qs_tier == 9 ? MYTHIC_ABOUT : qs_tier == 10 ? NOBLE_ABOUT : qs_tier == 11 ? EXPER_ABOUT : SCALE_ABOUT);
    if (qs_tier == 5) scale_games_setting(e, changed);
    ImGui::Dummy(ImVec2(0, px(4)));
    caption("Play style");
    push(BODY);
    ImGui::SetNextItemWidth(W);
    ImGui::PushStyleColor(ImGuiCol_FrameBg, v4(SURF2));
    ImGui::PushStyleColor(ImGuiCol_FrameBgHovered, v4(HOVER));
    ImGui::PushStyleColor(ImGuiCol_Button, v4(SURF2));            // the arrow box in the panel's colours
    ImGui::PushStyleColor(ImGuiCol_ButtonHovered, v4(HOVER));
    ImGui::PushStyleColor(ImGuiCol_Border, v4(LINE));
    ImGui::PushStyleColor(ImGuiCol_Header, v4(alpha(ACCENT, 0.16f)));
    ImGui::PushStyleColor(ImGuiCol_HeaderHovered, v4(HOVER));
    ImGui::PushStyleVar(ImGuiStyleVar_FrameBorderSize, 1.0f);
    bool qs_demon = qs_tier == 6 || qs_tier == 9 || qs_tier == 10 || qs_tier == 11;   // (custom, Nov 14: all Demon, no Wheelman; Nov 18:
                                                             //  nor all Mythic, Demon's rules; Nov 20: nor Noble; Mixed's Demons
    if (qs_demon && qs_style == HB_STYLE_WHEELMAN) qs_style = HB_STYLE_ANY;   //  get Any style: bots_panel)
    if (ImGui::BeginCombo("##qstyle", STYLE_NAME[qs_style])) {
        g_list_frame = ImGui::GetFrameCount();
        for (int k = 0; k < HB_STYLES; k++) {
            int st = k == 0 ? HB_STYLE_ANY : k - 1;
            if (ImGui::Selectable(STYLE_NAME[st], qs_style == st,
                                  qs_demon && st == HB_STYLE_WHEELMAN ? ImGuiSelectableFlags_Disabled : 0)) qs_style = st;
            if (qs_style == st) ImGui::SetItemDefaultFocus();   // (the keys start on what it is)
        }
        ImGui::EndCombo();
    }
    ImGui::PopStyleVar();
    ImGui::PopStyleColor(7);
    pop();
    line(18);
    int total = qs_per * qs_teams;
    char what[160];
    if (hb_panel_firefight) sprintf_s(what, "%d %s on your team.%s", total, total == 1 ? "bot" : "bots",
                                      r.n ? " Replaces the list you have now." : "");
    else sprintf_s(what, "%d bots: %d on each of %d teams.%s", total, qs_per, qs_teams,
                   r.n ? " Replaces the list you have now." : "");
    push(BODY);
    ImGui::PushStyleColor(ImGuiCol_Text, v4(r.n ? GOLD : TEXT));
    ImGui::TextWrapped("%s", what);
    ImGui::PopStyleColor();
    pop();
    if (!hb_panel_firefight) muted("In free-for-all game types every bot plays for itself.");
    ImGui::Dummy(ImVec2(0, px(10)));
    float bw = px(160);
    ImGui::SetCursorPosX(ImGui::GetCursorPosX() + W - 2 * bw - px(10));
    if (button("Cancel", SECONDARY, ImVec2(bw, px(44))) || esc_pressed()) ImGui::CloseCurrentPopup();
    ImGui::SameLine(0, px(10));
    char make[32]; sprintf_s(make, "Make %d bots", total);
    if (button(make, PRIMARY, ImVec2(bw, px(44)))) {
        roster_fill(r, qs_teams, qs_per, qs_tier, qs_style, seed());
        *e.difficulty = (uint32_t)qs_tier;
        g_sel = -1;
        changed = true;
        ImGui::CloseCurrentPopup();
    }
    ImGui::EndPopup();
}

// ------------------------------------------------------------------ the Settings tab. MCC's own Settings screen is a
// UE4 widget inside its packed UI (docs/research/08), so the tab lives in this panel., and no dev notes in the menu
// ("all that shit needs to be back end stuff only the devs can review in the files"): which games wear their own look
// is in docs/research/15-modern-customization.md.
static int g_tab = 0;                                    // 0 the bots list, 1 Settings, 2 Advanced, 3 Experimental
void bots_panel_debug_tab(int tab) { g_tab = tab; }      // native/panel_preview.cpp
static int rr_experience = 0;                            // the re-roll dialog's choices
static int rr_effects = 0;                               // 0 none, 1 rare, 2 common, 3 frequent
static int rr_species = 1;                               // 0 Spartans only, 1 mixed, 2 Elites only
static int rr_elite_share = 20;                          // mixed: the percent of bots rolled Elite (the games' own: 20-30)
static bool rr_failed = false;                           // the last re-roll could not write the file
void bots_panel_debug_reroll_failed(bool f) { rr_failed = f; }   // native/panel_preview.cpp
static const char* FX_NAME[4] = { "None", "Rare", "Common", "Frequent" };   // EFFECTS_LEVEL, as the menu says it

static bool tab(const char* label, bool on) {
    using namespace ui;
    push(BODY);
    ImVec2 ts = ImGui::CalcTextSize(label);
    ImVec2 p = ImGui::GetCursorScreenPos();
    bool hit = nav_button(label, ImVec2(ts.x + px(28), ts.y + px(16)));
    bool hov = ImGui::IsItemHovered();
    ImDrawList* dl = ImGui::GetWindowDrawList();
    dl->AddText(ImVec2(p.x + px(14), p.y + px(4)), on || hov ? TEXT : TEXT2, label);
    if (on) dl->AddRectFilled(ImVec2(p.x + px(10), p.y + ts.y + px(10)), ImVec2(p.x + ts.x + px(18), p.y + ts.y + px(13)), ACCENT);
    pop();
    return hit;
}

static void reroll_dialog(bots_panel_env& e, bool& changed) {
    using namespace ui;
    hb_roster& r = *e.roster;
    ImGui::SetNextWindowSize(ImVec2(px(660), 0));
    if (!ImGui::BeginPopupModal("Re-roll bot profiles", nullptr, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove))
        return;
    float W = ImGui::GetContentRegionAvail().x;
    push(TITLE);
    ImGui::TextUnformatted("Re-roll bot profiles");
    pop();
    muted("15 new bots: new names, clan tags and armor. Each keeps its look from match to match.");
    line(16);
    caption("Experience");
    static const char* EN[2] = { "Original Experience", "Modern Experience" };
    segmented("exp", EN, 2, &rr_experience, W);
    muted(rr_experience == 0 ? "Bot profiles only spawn with original content from each game."
                             : "Bot profiles can spawn with all armor customizations in MCC.");
    ImGui::Dummy(ImVec2(0, px(6)));
    caption("Armor effects");
    segmented("fx", FX_NAME, 4, &rr_effects, W);
    muted("Flaming helmets, lightning storms, hearts, pestilence and other armor effects from each game.");
    ImGui::Dummy(ImVec2(0, px(6)));
    // the Spartan / Elite mix: brain/looks.py elite_share
    caption("Species");
    static const char* SPN[3] = { "Spartans only", "Mixed", "Elites only" };
    segmented("species", SPN, 3, &rr_species, W);
    if (rr_species == 1) {                               // the mix: Spartans to the left, Elites to the right
        ImGui::Dummy(ImVec2(0, px(2)));
        push(SMALL);
        ImGui::PushStyleColor(ImGuiCol_Text, v4(TEXT2));
        ImGui::TextUnformatted("More Spartans");
        const char* rt = "More Elites";
        ImGui::SameLine(W - ImGui::CalcTextSize(rt).x);
        ImGui::TextUnformatted(rt);
        ImGui::PopStyleColor();
        pop();
        push(BODY);
        ImGui::PushStyleColor(ImGuiCol_FrameBg, v4(SURF2));
        ImGui::PushStyleColor(ImGuiCol_FrameBgHovered, v4(HOVER));
        ImGui::PushStyleColor(ImGuiCol_FrameBgActive, v4(HOVER));
        ImGui::PushStyleColor(ImGuiCol_SliderGrab, v4(ACCENT));
        ImGui::PushStyleColor(ImGuiCol_SliderGrabActive, v4(IM_COL32(150, 218, 255, 255)));
        ImGui::PushStyleColor(ImGuiCol_Border, v4(LINE));
        ImGui::PushStyleVar(ImGuiStyleVar_FrameBorderSize, 1.0f);
        ImGui::PushStyleVar(ImGuiStyleVar_GrabMinSize, px(18));
        ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(px(8), px(8)));
        ImGui::SetNextItemWidth(W);
        char fmt[48];
        sprintf_s(fmt, "%d%%%% Elites, %d%%%% Spartans", rr_elite_share, 100 - rr_elite_share);
        if (ImGui::SliderInt("##elites", &rr_elite_share, 0, 100, fmt, ImGuiSliderFlags_AlwaysClamp))
            rr_elite_share = (rr_elite_share + 2) / 5 * 5;   // (in steps of 5)
        ImGui::PopStyleVar(3);
        ImGui::PopStyleColor(6);
        pop();
    }
    muted(rr_species == 0 ? "Every bot is a Spartan." :
          rr_species == 2 ? "Every bot is an Elite in Halo 2, Halo 3, Halo: Reach and Halo 2: Anniversary. Halo: CE and "
                            "Halo 4 bots are always Spartans."
                          : "Halo: CE and Halo 4 bots are always Spartans.");
    line(18);
    push(BODY);
    ImGui::PushStyleColor(ImGuiCol_Text, v4(GOLD));
    ImGui::TextWrapped("Replaces your 15 bots. The bots in your list take the new names.");
    ImGui::PopStyleColor();
    if (rr_failed) {                                     // the file could not be written: say so, keep the dialog
        ImGui::PushStyleColor(ImGuiCol_Text, v4(DANGER));
        ImGui::TextWrapped("Couldn't save the new bots to native\\bin\\bot_profiles.ini. Check that the file isn't "
                           "read-only or open in another program, then re-roll again.");
        ImGui::PopStyleColor();
    }
    pop();
    ImGui::Dummy(ImVec2(0, px(10)));
    float bw = px(170);
    ImGui::SetCursorPosX(ImGui::GetCursorPosX() + W - 2 * bw - px(10));
    if (button("Cancel", SECONDARY, ImVec2(bw, px(44))) || esc_pressed()) {
        rr_failed = false;
        ImGui::CloseCurrentPopup();
    }
    ImGui::SameLine(0, px(10));
    if (button("Re-roll", PRIMARY, ImVec2(bw, px(44)))) {
        rr_failed = !profiles_reroll(g_prof_path, rr_experience, rr_effects, seed(), rr_species, rr_elite_share);
        if (!rr_failed) {
            roster_rename_all(r, seed());
            changed = true;
            ImGui::CloseCurrentPopup();
        }
    }
    ImGui::EndPopup();
}

// ------------------------------------------------------------------ the bot editor (Settings: click a bot's name)
// the player: click a bot in Settings to change its name, clan tag and look in each game; "a professional and neat
// looking pop up menu that changes the bot in realtime and close simply close again". Values are each game's own
// numbers (maps/_looks/<game>.json); Random leaves a field to the bot's look seed. Every change is saved to
// bot_profiles.ini at once (the 4th field, brain/looks.py overrides_of) and worn from the next match.
struct swatch { const char* name; ImU32 col; };
// Halo: CE's colour order (0 White ... 17 Salmon; live: 3 is blue), maps/_looks/ce.json
static const swatch CE_COL[18] = {
    {"White", IM_COL32(226, 226, 226, 255)}, {"Black", IM_COL32(28, 28, 30, 255)}, {"Red", IM_COL32(180, 28, 28, 255)},
    {"Blue", IM_COL32(32, 60, 176, 255)}, {"Gray", IM_COL32(118, 118, 118, 255)}, {"Yellow", IM_COL32(222, 202, 40, 255)},
    {"Green", IM_COL32(40, 140, 40, 255)}, {"Pink", IM_COL32(236, 128, 178, 255)}, {"Purple", IM_COL32(110, 36, 150, 255)},
    {"Cyan", IM_COL32(40, 190, 210, 255)}, {"Cobalt", IM_COL32(52, 82, 150, 255)}, {"Orange", IM_COL32(228, 120, 24, 255)},
    {"Teal", IM_COL32(30, 140, 130, 255)}, {"Sage", IM_COL32(118, 140, 96, 255)}, {"Brown", IM_COL32(102, 66, 32, 255)},
    {"Tan", IM_COL32(190, 160, 110, 255)}, {"Maroon", IM_COL32(110, 22, 32, 255)}, {"Salmon", IM_COL32(236, 140, 120, 255)} };
// Halo 2's 18 (docs/research/13 order), maps/_looks/h2.json
static const swatch H2_COL[18] = {
    {"White", IM_COL32(222, 222, 222, 255)}, {"Steel", IM_COL32(112, 120, 128, 255)}, {"Red", IM_COL32(178, 30, 30, 255)},
    {"Orange", IM_COL32(226, 116, 28, 255)}, {"Gold", IM_COL32(210, 170, 50, 255)}, {"Olive", IM_COL32(110, 112, 46, 255)},
    {"Green", IM_COL32(44, 136, 44, 255)}, {"Sage", IM_COL32(120, 142, 100, 255)}, {"Cyan", IM_COL32(44, 186, 206, 255)},
    {"Teal", IM_COL32(28, 132, 124, 255)}, {"Cobalt", IM_COL32(50, 80, 152, 255)}, {"Blue", IM_COL32(36, 62, 182, 255)},
    {"Violet", IM_COL32(126, 76, 186, 255)}, {"Purple", IM_COL32(100, 34, 140, 255)}, {"Pink", IM_COL32(232, 124, 176, 255)},
    {"Crimson", IM_COL32(142, 18, 40, 255)}, {"Brown", IM_COL32(100, 64, 32, 255)}, {"Tan", IM_COL32(188, 158, 108, 255)} };
// Halo 3's 30 (0 Steel ... 29 Khaki), maps/_looks/h3.json
static const swatch H3_COL[30] = {
    {"Steel", IM_COL32(104, 112, 120, 255)}, {"Silver", IM_COL32(176, 180, 186, 255)}, {"White", IM_COL32(228, 228, 228, 255)},
    {"Red", IM_COL32(176, 26, 26, 255)}, {"Mauve", IM_COL32(176, 112, 138, 255)}, {"Salmon", IM_COL32(234, 134, 116, 255)},
    {"Orange", IM_COL32(226, 114, 24, 255)}, {"Coral", IM_COL32(240, 120, 90, 255)}, {"Peach", IM_COL32(244, 182, 140, 255)},
    {"Gold", IM_COL32(206, 164, 44, 255)}, {"Yellow", IM_COL32(226, 206, 40, 255)}, {"Pale", IM_COL32(232, 222, 168, 255)},
    {"Sage", IM_COL32(120, 142, 98, 255)}, {"Green", IM_COL32(42, 138, 42, 255)}, {"Olive", IM_COL32(108, 110, 44, 255)},
    {"Teal", IM_COL32(28, 132, 124, 255)}, {"Aqua", IM_COL32(64, 196, 186, 255)}, {"Cyan", IM_COL32(42, 186, 208, 255)},
    {"Blue", IM_COL32(36, 62, 180, 255)}, {"Cobalt", IM_COL32(50, 80, 150, 255)}, {"Sapphire", IM_COL32(26, 46, 120, 255)},
    {"Violet", IM_COL32(124, 76, 184, 255)}, {"Orchid", IM_COL32(186, 112, 196, 255)}, {"Lavender", IM_COL32(176, 158, 220, 255)},
    {"Crimson", IM_COL32(140, 18, 38, 255)}, {"Ruby Wine", IM_COL32(104, 20, 44, 255)}, {"Pink", IM_COL32(232, 126, 178, 255)},
    {"Brown", IM_COL32(100, 64, 32, 255)}, {"Tan", IM_COL32(188, 158, 108, 255)}, {"Khaki", IM_COL32(170, 160, 112, 255)} };
// Halo: Reach's 30 and Halo 4's 30 (the same names and order: 0 Steel ... 29 Pale), MCC's own values
// (Data/UI/playercustomization.xml), maps/_looks/reach.json / h4.json
static const swatch REACH_COL[30] = {
    {"Steel", IM_COL32(77, 77, 77, 255)}, {"Silver", IM_COL32(129, 129, 129, 255)}, {"White", IM_COL32(204, 204, 204, 255)},
    {"Brown", IM_COL32(75, 63, 38, 255)}, {"Tan", IM_COL32(126, 89, 64, 255)}, {"Khaki", IM_COL32(176, 141, 121, 255)},
    {"Sage", IM_COL32(103, 106, 89, 255)}, {"Olive", IM_COL32(108, 119, 74, 255)}, {"Drab", IM_COL32(148, 173, 97, 255)},
    {"Forest", IM_COL32(45, 94, 49, 255)}, {"Green", IM_COL32(71, 141, 87, 255)}, {"Sea Foam", IM_COL32(110, 172, 121, 255)},
    {"Teal", IM_COL32(36, 108, 105, 255)}, {"Aqua", IM_COL32(55, 141, 140, 255)}, {"Cyan", IM_COL32(100, 186, 183, 255)},
    {"Blue", IM_COL32(47, 71, 99, 255)}, {"Cobalt", IM_COL32(81, 99, 137, 255)}, {"Ice", IM_COL32(113, 145, 186, 255)},
    {"Violet", IM_COL32(69, 68, 110, 255)}, {"Orchid", IM_COL32(101, 96, 152, 255)}, {"Lavender", IM_COL32(115, 113, 160, 255)},
    {"Maroon", IM_COL32(92, 31, 30, 255)}, {"Brick", IM_COL32(144, 6, 6, 255)}, {"Rose", IM_COL32(197, 115, 117, 255)},
    {"Rust", IM_COL32(116, 36, 27, 255)}, {"Coral", IM_COL32(209, 114, 70, 255)}, {"Peach", IM_COL32(198, 148, 118, 255)},
    {"Gold", IM_COL32(114, 63, 28, 255)}, {"Yellow", IM_COL32(171, 119, 8, 255)}, {"Pale", IM_COL32(214, 200, 128, 255)} };
static const swatch H4_COL[30] = {
    {"Steel", IM_COL32(100, 100, 100, 255)}, {"Silver", IM_COL32(156, 156, 156, 255)}, {"White", IM_COL32(216, 216, 216, 255)},
    {"Brown", IM_COL32(115, 91, 72, 255)}, {"Tan", IM_COL32(159, 126, 106, 255)}, {"Khaki", IM_COL32(204, 169, 148, 255)},
    {"Sage", IM_COL32(117, 124, 89, 255)}, {"Olive", IM_COL32(151, 166, 110, 255)}, {"Drab", IM_COL32(183, 202, 140, 255)},
    {"Forest", IM_COL32(56, 122, 71, 255)}, {"Green", IM_COL32(90, 173, 112, 255)}, {"Sea Foam", IM_COL32(136, 205, 145, 255)},
    {"Teal", IM_COL32(51, 136, 132, 255)}, {"Aqua", IM_COL32(75, 178, 176, 255)}, {"Cyan", IM_COL32(127, 220, 216, 255)},
    {"Blue", IM_COL32(63, 96, 131, 255)}, {"Cobalt", IM_COL32(101, 129, 165, 255)}, {"Ice", IM_COL32(141, 176, 217, 255)},
    {"Violet", IM_COL32(95, 93, 141, 255)}, {"Orchid", IM_COL32(126, 122, 183, 255)}, {"Lavender", IM_COL32(166, 163, 221, 255)},
    {"Maroon", IM_COL32(162, 67, 67, 255)}, {"Brick", IM_COL32(211, 70, 70, 255)}, {"Rose", IM_COL32(234, 148, 148, 255)},
    {"Rust", IM_COL32(180, 88, 43, 255)}, {"Coral", IM_COL32(236, 125, 66, 255)}, {"Peach", IM_COL32(235, 173, 137, 255)},
    {"Gold", IM_COL32(178, 132, 48, 255)}, {"Yellow", IM_COL32(222, 196, 79, 255)}, {"Pale", IM_COL32(241, 235, 123, 255)} };
// Reach's visor tints by the value its Armory writes (appearance +0x2B, maps/_looks/reach_armory.json): the catalog
// lists Default, Silver, Blue, Black, Gold (MCC's order) and writes 0, 1, 2, 4, 3. The shades are by eye
static const float REACH_VISOR[5][3] = { {0.80f, 0.56f, 0.16f}, {0.62f, 0.66f, 0.70f}, {0.18f, 0.40f, 0.86f},
                                         {0.92f, 0.74f, 0.18f}, {0.07f, 0.07f, 0.08f} };
// Halo 4's visors by the appearance byte (+0x4B, its Armory's slot 13): front and rim colour from the game's own
// globals.globals visor colors block (H4EK tags; names default, visor2-9, wetwork, operator, pioneer, pathfinder,
// engineer, stalker, rogue, tracker), checked live on 9 of them (Haven lineup: 0 blue, 5 red, 6 magenta, 7 green,
// 12 a red rim)
static const float H4_VISOR[17][6] = {
    {0.000f, 0.006f, 0.191f, 0.000f, 0.521f, 1.000f},
    {1.000f, 0.000f, 0.000f, 0.539f, 0.058f, 0.000f},
    {1.000f, 1.000f, 1.000f, 0.451f, 0.451f, 0.451f},
    {0.216f, 0.216f, 0.216f, 0.000f, 0.000f, 0.000f},
    {0.000f, 0.319f, 1.000f, 0.000f, 1.000f, 0.665f},
    {0.000f, 0.030f, 0.120f, 1.000f, 0.072f, 0.000f},
    {0.863f, 0.000f, 0.863f, 0.102f, 0.716f, 0.716f},
    {0.063f, 0.091f, 0.003f, 0.000f, 0.880f, 0.188f},
    {0.730f, 0.361f, 0.120f, 0.392f, 0.178f, 0.084f},
    {0.000f, 0.521f, 1.000f, 1.000f, 0.144f, 0.000f},
    {0.939f, 0.266f, 0.305f, 0.319f, 0.000f, 1.000f},
    {0.468f, 0.947f, 1.000f, 0.301f, 0.546f, 0.939f},
    {0.000f, 1.000f, 0.301f, 1.000f, 0.109f, 0.000f},
    {0.701f, 0.262f, 0.905f, 0.000f, 0.381f, 0.617f},
    {1.000f, 1.000f, 0.048f, 0.202f, 0.202f, 0.202f},
    {1.000f, 0.100f, 0.000f, 0.246f, 0.262f, 0.533f},
    {0.301f, 0.000f, 0.680f, 0.175f, 0.000f, 0.651f} };
struct piece { int v; const char* name; };
// Halo 3 pieces by the map's customization table index (maps/_looks/h3.json "original" / "modern" / "names"): the
// Original values first (the count Original Experience shows), then MCC's (Modern only). tools/test_looks.py checks
static const int H3_HELMET_ORIGINAL = 10, H3_SHOULDER_ORIGINAL = 7, H3_CHEST_ORIGINAL = 7;
static const piece H3_HELMET[] = { {0, "Mark VI"}, {1, "CQB"}, {2, "EOD"}, {3, "EVA"}, {4, "Hayabusa"},
    {5, "Mark V"}, {6, "ODST"}, {7, "Recon"}, {9, "Scout"}, {10, "Security"}, {8, "Rogue"}, {11, "Air Assault"},
    {12, "Base"}, {14, "Chameleon"}, {15, "CQB (MCC)"}, {16, "Demo"}, {17, "Dynamo"}, {18, "Enigma"},
    {19, "EOD (MCC)"}, {20, "EVA (MCC)"}, {22, "Ghoul"}, {23, "Gungnir"}, {24, "Hammerhead"}, {25, "Hayabusa (MCC)"},
    {26, "Lancer"}, {27, "Mark V (MCC)"}, {28, "Mark VI (MCC)"}, {29, "Mongoose"}, {30, "Navigator"}, {31, "NiHard"},
    {32, "ODST (MCC)"}, {33, "Oracle"}, {35, "Poncho"}, {36, "Recon (MCC)"}, {37, "Rhino"}, {38, "Rogue (MCC)"},
    {39, "Scout (MCC)"}, {40, "Security (MCC)"}, {41, "Seeker"}, {45, "Warrior"}, {46, "Raven 1"}, {47, "Raven 2"},
    {48, "Raven 3"}, {49, "Raven 4"}, {50, "Belos Heran"}, {51, "Belos Syntrofos"}, {52, "Belos Kerata"},
    {53, "Belos Leontokardos"}, {54, "Belos Stheno"}, {55, "Belos Cerberus"}, {56, "Blackguard Warfeast"},
    {57, "Blackguard Fallen Equerry"}, {58, "Blackguard Forsaken Dragon"}, {59, "Blackguard Carrion Crow"},
    {60, "Blackguard Sorrowful Visage"}, {61, "Blackguard Ashen Crown"}, {62, "Drengr Skald"},
    {63, "Drengr Valdemar"}, {64, "Drengr Dvalinn"}, {65, "Drengr Nari"}, {66, "Drengr Thyra"}, {67, "Drengr Tyr"},
    {68, "SPI"} };
static const piece H3_SHOULDER[] = { {0, "Mark VI"}, {1, "CQB"}, {2, "EOD"}, {3, "EVA"}, {4, "Hayabusa"},
    {5, "Recon"}, {6, "Scout"}, {7, "Security"}, {8, "Air Assault"}, {9, "Base"}, {11, "Chameleon"},
    {12, "CQB (MCC)"}, {13, "Demo"}, {14, "Dynamo"}, {15, "Enigma"}, {16, "EOD (MCC)"}, {17, "EVA (MCC)"},
    {19, "Ghoul"}, {20, "Gungnir"}, {21, "Hammerhead"}, {22, "Hayabusa (MCC)"}, {24, "Lancer"},
    {25, "Mark VI (MCC)"}, {26, "Mongoose"}, {27, "Navigator"}, {28, "NiHard"}, {29, "Oracle"}, {31, "Poncho"},
    {32, "Recon (MCC)"}, {33, "Rhino"}, {34, "Scout (MCC)"}, {35, "Security (MCC)"}, {36, "Seeker"}, {40, "Warrior"},
    {41, "Raven 1"}, {42, "Raven 2"}, {43, "Raven 3"}, {44, "Raven 4"}, {45, "Belos"}, {46, "Belos Ornate"},
    {47, "Belos Lionmarked"}, {48, "Belos Dartbreaker"}, {49, "Belos Valorous"}, {50, "Belos Lionbreaker"},
    {51, "Blackguard"}, {52, "Blackguard Knight of Verent"}, {53, "Blackguard Knight of Venezia"},
    {54, "Blackguard Knight of Aleria"}, {55, "Blackguard Knight of Madrigal"}, {56, "Drengr Oathbound"},
    {57, "Drengr Thornbound"}, {58, "Drengr Fangbound"}, {59, "Drengr Scalebound"}, {60, "SPI"}, {61, "Xbox"} };
static const piece H3_CHEST[] = { {0, "Mark VI"}, {2, "CQB"}, {3, "EOD"}, {4, "EVA"}, {5, "Hayabusa"}, {6, "Katana"},
    {13, "Flaming Head"}, {1, "Flaming Head (2007)"}, {7, "Recon"}, {8, "Scout"}, {10, "Air Assault"}, {11, "Base"},
    {14, "Chameleon"}, {15, "CQB (MCC)"}, {16, "Demo"}, {17, "Dynamo"}, {18, "Enigma"}, {19, "EOD (MCC)"},
    {20, "EVA (MCC)"}, {22, "Ghoul"}, {23, "Gungnir"}, {24, "Hammerhead"}, {25, "Hayabusa (MCC)"},
    {26, "Katana (MCC)"}, {28, "Lancer"}, {29, "Mark VI (MCC)"}, {30, "Mongoose"}, {31, "Navigator"}, {32, "NiHard"},
    {33, "Oracle"}, {35, "Poncho"}, {36, "Recon (MCC)"}, {37, "Rhino"}, {38, "Scout (MCC)"}, {40, "Seeker"},
    {44, "Warrior"}, {45, "Raven 1"}, {46, "Raven 2"}, {47, "Raven 3"}, {48, "Raven 4"}, {49, "Belos Kardia"},
    {50, "Belos Lochagos"}, {51, "Blackguard Banetouched"}, {52, "Blackguard Margrave"}, {53, "Drengr Geirfugl"},
    {54, "Drengr Vinr"}, {55, "SPI"} };
// Halo 3 Modern's other pieces (MCC's order and names; the ones with no geometry left out: maps/_looks/h3.json)
static const piece H3_ARMS[] = { {0, "Mark VI"}, {1, "Air Assault"}, {2, "Base"}, {4, "Chameleon"}, {5, "Demo"},
    {6, "Dynamo"}, {7, "Enigma"}, {9, "Gungnir"}, {10, "Hammerhead"}, {11, "Lancer"}, {12, "Mark VI (MCC)"},
    {13, "NiHard"}, {14, "Oracle"}, {16, "Poncho"}, {17, "Rhino"}, {21, "Warrior"}, {22, "Raven 1"}, {23, "Raven 2"},
    {24, "Raven 3"}, {25, "Raven 4"}, {26, "Belos Chosen"}, {27, "Belos Lionmarked"}, {28, "Blackguard Bane Marked"},
    {29, "Blackguard Sorrow Marked"}, {30, "Drengr Scandalizer Spines"}, {31, "Drengr Truthteller Spines"},
    {32, "SPI"} };
static const piece H3_LEGS[] = { {0, "Mark VI"}, {1, "Air Assault"}, {2, "Base"}, {4, "Chameleon"}, {5, "Demo"},
    {6, "Dynamo"}, {7, "Enigma"}, {9, "Ghoul"}, {10, "Gungnir"}, {11, "Hammerhead"}, {13, "Lancer"},
    {14, "Mark VI (MCC)"}, {15, "Mongoose"}, {16, "Navigator"}, {17, "NiHard"}, {18, "Oracle"}, {20, "Poncho"},
    {21, "Rhino"}, {22, "Seeker"}, {26, "Warrior"}, {27, "Raven 1"}, {28, "Raven 2"}, {29, "Raven 3"},
    {30, "Raven 4"}, {31, "Belos Chosen"}, {32, "Belos Lionmark"}, {33, "Blackguard Far Isle Keep"},
    {34, "Blackguard Tribute Keep"}, {35, "Drengr Far Striders"}, {36, "Drengr Traveller's Striders"}, {37, "SPI"} };
static const piece H3_SUIT[] = { {0, "Mark VI"}, {1, "Base"}, {2, "Tier 1"}, {3, "Tier 2"}, {4, "Gen2 Azure"},
    {5, "Gen2 Gunmetal"}, {6, "Gen2 Maroon"}, {7, "Gen2 Army Green"}, {8, "Gen2 Burnt Ground"}, {9, "Gen2 Cold Mud"},
    {10, "Gen2 Purplex"}, {11, "Gen2 Slate Grey"}, {12, "Gen2 Tinted Smoke"}, {13, "Gen2 Umber"},
    {14, "Gen2 Chainmail"}, {15, "Gen2 Latticeweave"}, {16, "Gen2 Dragonscale"} };
static const piece H3_BACKPACK[] = { {0, "None"}, {1, "Raven 1"}, {2, "Raven 2"}, {3, "Raven 3"}, {4, "Raven 4"},
    {5, "Pulaski"}, {6, "Sword and Board"}, {7, "Katana"}, {15, "Evalach's Lament"}, {14, "Ironburst"},
    {19, "Last Word"}, {13, "Law's End"}, {8, "Lionheart Shield"}, {18, "Oaklimb"}, {17, "Ravenoak"},
    {16, "Reaver's Tooth"}, {10, "Seafoam Trident"}, {12, "Sorrowmourn"}, {11, "Taygetus Dory"},
    {9, "Thessalian Bow"}, {20, "Grunt Plush"}, {21, "Rucksack"}, {22, "Fronkbox"}, {23, "X-Pack"}, {24, "Xbox"},
    {25, "Chiefguy"} };
// Halo 3 Elite pieces by the map's customization table index, one order for the helmet, shoulders and chest
// (+0x4E-0x51: the 2007 sets, MCC's meshes of them, Series 7's) and one for the arms and legs (+0x52, +0x53), named as
// maps/_looks/h3.json "names" (matched by renders against Halopedia's): the Original values first
static const int H3_ELITE_ORIGINAL = 5, H3_ELITE_LIMB_ORIGINAL = 1;
static const piece H3_ELITE[] = { {0, "Combat"}, {2, "Assault"}, {1, "Flight"}, {3, "Ascetic"}, {4, "Commando"},
    {5, "Combat (MCC)"}, {7, "Assault (MCC)"}, {6, "Flight (MCC)"}, {8, "Ascetic (MCC)"}, {9, "Commando (MCC)"},
    {11, "Accord"}, {14, "Artisan"}, {12, "General"}, {10, "Keepward"}, {15, "Ossoona"}, {13, "Scion"},
    {16, "Seneschal"} };
static const piece H3_ELITE_LIMB[] = { {0, "Combat"}, {1, "Combat (MCC)"}, {3, "Accord"}, {6, "Artisan"},
    {4, "General"}, {2, "Keepward"}, {7, "Ossoona"}, {5, "Scion"}, {8, "Seneschal"} };
// Halo: CE's and Halo 3's visors (MCC's: Modern only; Original the default) by the value botcore sends (CE +0x46: the
// unlockdb order from 0x87; Halo 3 +0x6C: MCC-Win64-Shipping.exe's H3_VISOR_* order from 1), named as MCC's menu (maps/
// _looks ce.json / h3.json "names"); each with a colour for the 3D bot, by eye from its name (the animated ones a tint)
static const int CE_VISOR_ORIGINAL = 1, H3_VISOR_ORIGINAL = 1;
static const piece CE_VISOR[] = { {135, "Default"}, {136, "Bronze"}, {137, "Silver"}, {138, "Platinum"},
    {139, "Onyx"}, {140, "Groovy"}, {141, "Spectrum"}, {142, "Pastel Purple"}, {143, "Pastel Blue"},
    {144, "Pastel Green"}, {145, "Pastel Yellow"}, {146, "Pastel Orange"}, {147, "Pastel Red"}, {148, "Dark Purple"},
    {149, "Dark Blue"}, {150, "Dark Green"}, {151, "Dark Yellow"}, {152, "Dark Orange"}, {153, "Dark Red"},
    {154, "Purple"}, {155, "Blue"}, {156, "Green"}, {157, "Yellow"}, {158, "Orange"}, {159, "Red"},
    {160, "Pearlescent Purple"}, {161, "Pearlescent Blue"}, {162, "Pearlescent Green"}, {163, "Pearlescent Yellow"},
    {164, "Pearlescent Orange"}, {165, "Pearlescent Red"} };
static const float CE_VISOR_RGB[31][3] = { {0.80f, 0.56f, 0.16f}, {0.55f, 0.34f, 0.18f}, {0.70f, 0.72f, 0.75f},
    {0.86f, 0.87f, 0.89f}, {0.06f, 0.06f, 0.07f}, {0.72f, 0.28f, 0.78f}, {0.45f, 0.75f, 0.55f},
    {0.72f, 0.62f, 0.90f}, {0.62f, 0.78f, 0.95f}, {0.66f, 0.90f, 0.66f}, {0.95f, 0.92f, 0.60f},
    {0.98f, 0.76f, 0.55f}, {0.95f, 0.62f, 0.62f}, {0.25f, 0.10f, 0.35f}, {0.08f, 0.14f, 0.40f},
    {0.08f, 0.28f, 0.10f}, {0.45f, 0.38f, 0.05f}, {0.50f, 0.22f, 0.04f}, {0.40f, 0.05f, 0.05f},
    {0.50f, 0.20f, 0.75f}, {0.15f, 0.35f, 0.90f}, {0.20f, 0.70f, 0.20f}, {0.95f, 0.85f, 0.10f},
    {0.95f, 0.50f, 0.10f}, {0.85f, 0.12f, 0.12f}, {0.78f, 0.55f, 0.95f}, {0.55f, 0.80f, 1.00f},
    {0.60f, 0.95f, 0.70f}, {1.00f, 0.95f, 0.65f}, {1.00f, 0.75f, 0.45f}, {1.00f, 0.55f, 0.55f} };
static const piece H3_VISOR[] = { {1, "Default"}, {2, "Bronze"}, {3, "Silver"}, {4, "Platinum"}, {5, "Onyx"},
    {6, "Groovy"}, {7, "Spectrum"}, {8, "Pastel Purple"}, {9, "Pastel Blue"}, {10, "Pastel Green"},
    {11, "Pastel Yellow"}, {12, "Pastel Orange"}, {13, "Pastel Red"}, {14, "Dark Purple"}, {15, "Dark Blue"},
    {16, "Dark Green"}, {17, "Dark Yellow"}, {18, "Dark Orange"}, {19, "Dark Red"}, {20, "Purple"}, {21, "Blue"},
    {22, "Green"}, {23, "Yellow"}, {24, "Orange"}, {25, "Red"}, {26, "Pearlescent Purple"}, {27, "Pearlescent Blue"},
    {28, "Pearlescent Green"}, {29, "Pearlescent Yellow"}, {30, "Pearlescent Orange"}, {31, "Pearlescent Red"},
    {32, "Another Sunrise"}, {33, "Cool Depths"}, {34, "Neon"}, {35, "Burn Radius"}, {36, "Nebula"},
    {37, "Old Salt"}, {38, "Patina"}, {39, "Plated"}, {40, "Red Shift"}, {41, "Shadow"}, {42, "Shoreline Sunset"},
    {43, "Tall Tales"}, {44, "Turbulence"}, {45, "Uncontrolled Growth"}, {46, "Creamsicle"}, {47, "80s"},
    {48, "Auntie Dot"}, {49, "Code"}, {50, "Ice"}, {51, "Lava"}, {52, "Prism Scan"}, {53, "Scan Dots"},
    {54, "Scanner"}, {55, "Scrambler"}, {56, "Sunset"}, {57, "Teals"}, {58, "Tracker"} };
static const float H3_VISOR_RGB[58][3] = { {0.80f, 0.56f, 0.16f}, {0.55f, 0.34f, 0.18f}, {0.70f, 0.72f, 0.75f},
    {0.86f, 0.87f, 0.89f}, {0.06f, 0.06f, 0.07f}, {0.72f, 0.28f, 0.78f}, {0.45f, 0.75f, 0.55f},
    {0.72f, 0.62f, 0.90f}, {0.62f, 0.78f, 0.95f}, {0.66f, 0.90f, 0.66f}, {0.95f, 0.92f, 0.60f},
    {0.98f, 0.76f, 0.55f}, {0.95f, 0.62f, 0.62f}, {0.25f, 0.10f, 0.35f}, {0.08f, 0.14f, 0.40f},
    {0.08f, 0.28f, 0.10f}, {0.45f, 0.38f, 0.05f}, {0.50f, 0.22f, 0.04f}, {0.40f, 0.05f, 0.05f},
    {0.50f, 0.20f, 0.75f}, {0.15f, 0.35f, 0.90f}, {0.20f, 0.70f, 0.20f}, {0.95f, 0.85f, 0.10f},
    {0.95f, 0.50f, 0.10f}, {0.85f, 0.12f, 0.12f}, {0.78f, 0.55f, 0.95f}, {0.55f, 0.80f, 1.00f},
    {0.60f, 0.95f, 0.70f}, {1.00f, 0.95f, 0.65f}, {1.00f, 0.75f, 0.45f}, {1.00f, 0.55f, 0.55f},
    {0.95f, 0.55f, 0.35f}, {0.10f, 0.35f, 0.55f}, {0.95f, 0.20f, 0.80f}, {0.95f, 0.35f, 0.10f},
    {0.45f, 0.25f, 0.75f}, {0.40f, 0.55f, 0.65f}, {0.35f, 0.65f, 0.55f}, {0.75f, 0.70f, 0.55f},
    {0.80f, 0.15f, 0.20f}, {0.10f, 0.08f, 0.14f}, {0.90f, 0.55f, 0.35f}, {0.65f, 0.45f, 0.75f},
    {0.30f, 0.40f, 0.70f}, {0.35f, 0.75f, 0.25f}, {1.00f, 0.70f, 0.45f}, {0.85f, 0.30f, 0.85f},
    {0.30f, 0.70f, 0.95f}, {0.15f, 0.85f, 0.35f}, {0.70f, 0.92f, 1.00f}, {0.95f, 0.30f, 0.05f},
    {0.70f, 0.60f, 0.95f}, {0.25f, 0.85f, 0.90f}, {0.20f, 0.90f, 0.60f}, {0.55f, 0.45f, 0.70f},
    {0.98f, 0.50f, 0.20f}, {0.15f, 0.65f, 0.65f}, {0.90f, 0.35f, 0.20f} };
static const piece H2A_SET[] = { {0, "Mark VI"}, {1, "Centurion"}, {2, "Hoplite"} };
// Modern Experience: each H2A piece from the three sets or MCC's 77 (ca_lockout.map's customization table indices,
// maps/_looks/h2a.json "modern" / "names"); forearms and legs share one list
static const piece H2A_HELMET[] = { {0, "Mark VI"}, {1, "Centurion"}, {2, "Hoplite"}, {7, "Orion"},
    {8, "Bioroid Apollyon"}, {9, "Bioroid Israfil"}, {10, "Bioroid Tithonus"}, {11, "Megaframe"},
    {12, "Trooper Falco"}, {13, "Trooper Buzzkill"}, {14, "Trooper Tusk"}, {15, "Trooper Hog"},
    {16, "Trooper Seawing"}, {17, "Trooper Sandsting"}, {18, "Breach Scout"}, {19, "Breach Link"},
    {20, "Panzerdoll Firefox"}, {21, "Panzerdoll Cindersnake"}, {22, "Panzerdoll Infernowolf"},
    {23, "Panzerdoll Blazeknight"} };
static const piece H2A_CHEST[] = { {0, "Mark VI"}, {1, "Centurion"}, {2, "Hoplite"}, {7, "Orion"},
    {8, "Bioroid Alpha Strain"}, {9, "Bioroid Beta Strain"}, {10, "Megaframe"}, {11, "Trooper Falco"},
    {12, "Trooper Buzzkill"}, {13, "Trooper Tusk"}, {14, "Trooper Hog"}, {15, "Trooper Seawing"},
    {16, "Trooper Sandsting"}, {17, "Breach A"}, {18, "Breach B"}, {19, "Panzerdoll Vectorslash"},
    {20, "Panzerdoll Orbcutter"} };
static const piece H2A_SHOULDER[] = { {0, "Mark VI"}, {1, "Centurion"}, {2, "Hoplite"}, {3, "Orion"},
    {4, "Bioroid Eliminator-Type"}, {5, "Bioroid Guardian-Type"}, {6, "Bioroid Meld-Type"},
    {7, "Bioroid Sensor-Type"}, {8, "Megaframe"}, {9, "Trooper Falco"}, {10, "Trooper Buzzkill"},
    {11, "Trooper Tusk"}, {12, "Trooper Hog"}, {13, "Trooper Seawing"}, {14, "Trooper Sandsting"}, {15, "Breach A"},
    {16, "Breach B"}, {17, "Panzerdoll Y-1G Panel"}, {18, "Panzerdoll ZKU-06 Panel"},
    {19, "Panzerdoll Zerotype Panel"}, {20, "Panzerdoll Impulsecrit Panel"} };
static const piece H2A_LIMB[] = { {0, "Mark VI"}, {1, "Centurion"}, {2, "Hoplite"}, {6, "Orion"}, {7, "Bioroid"},
    {8, "Megaframe"}, {9, "Trooper"}, {10, "Panzerdoll"} };
static const piece SPECIES[] = { {0, "Spartan"}, {1, "Elite"} };
#include "look_names.h"                                  // Reach's and Halo 4's Armory, named (tools/look_names.py)

struct ed_game { const char* key; const char* name; const char* art; bool species; };
// the games down the left: the logo (native/bin/art, tools/panel_art.py) and the title
static const ed_game ED_GAMES[6] = { {"ce", "Halo: Combat Evolved", "ce", false}, {"h2", "Halo 2", "h2", true},
    {"h3", "Halo 3", "h3", true}, {"reach", "Halo: Reach", "reach", true}, {"h2a", "Halo 2: Anniversary", "h2a", true},
    {"h4", "Halo 4", "h4", false} };
static int g_edit = -1;                                  // the profile being viewed
static int g_edit_game = 2;                              // ED_GAMES index
static int g_edit_view = -1;                             // Reach: the species shown (-1 its preferred one)
static bool g_edit_failed = false;                       // the last save could not write the file
static char g_edit_name[16], g_edit_clan[6];

static void ed_set(const char* game, const char* field, int v, bool& dirty) {
    char key[40]; sprintf_s(key, "%s.%s", game, field);
    profile_over_set(g_edit, key, v);
    dirty = true;
}
static int ed_over(const char* game, const char* field) {     // set by hand in this view, or -1
    char key[40]; sprintf_s(key, "%s.%s", game, field);
    return profile_over_get(g_edit, key);
}
static int rolled_species(int G) {
    int r = look_get(g_prof[g_edit], ED_GAMES[G].key, false, "rolled_species");
    return r >= 0 ? r : 0;
}
// the species this bot is shown as in a game: its preferred one (set here, else rolled), or Reach's other one
static int ed_species(int G) {
    const char* g = ED_GAMES[G].key;
    int pref = ed_over(g, "species");
    if (pref < 0) pref = look_get(g_prof[g_edit], g, false, G == 2 ? "model" : "species");
    if (pref < 0) pref = 0;
    return G == 3 && g_edit_view >= 0 ? g_edit_view : pref;
}
// whether the bot is shown as the species it did not roll (bot_looks.ini's "other" line)
static bool ed_other(int G) {
    int own = look_get(g_prof[g_edit], ED_GAMES[G].key, false, G == 2 ? "model" : "species");
    return ED_GAMES[G].species && own >= 0 && ed_species(G) != own;
}
// what the bot wears: set by hand, else the roll (as its own species, or as the other one when shown as that)
static int ed_roll(int G, const char* field) { return look_get(g_prof[g_edit], ED_GAMES[G].key, ed_other(G), field); }
static int ed_value(int G, const char* field) {
    int v = ed_over(ED_GAMES[G].key, field);
    return v >= 0 ? v : ed_roll(G, field);
}
// a text field of what it wears (Reach's pieces), the same way
static void ed_text(int G, const char* field, char* out, size_t cap) {
    look_text(g_prof[g_edit], ED_GAMES[G].key, ed_other(G), field, out, cap);
}

// a picker's cell on the page's grid: columns `cw` wide 12 apart, rows of a caption and a box
static void ed_at(ImVec2 r0, int col, int row, float cw) {
    ImGui::SetCursorPos(ImVec2(r0.x + col * (cw + ui::px(12)), r0.y + row * ui::px(72)));
}

// a caption with "Changed" beside it when the value was set by hand
static void ed_caption(const char* label, bool changed) {
    using namespace ui;
    caption(label);
    if (changed) {
        ImGui::SameLine(0, px(8));
        push(SMALL);
        ImGui::PushStyleColor(ImGuiCol_Text, v4(GOLD));
        ImGui::TextUnformatted("CHANGED");
        ImGui::PopStyleColor();
        pop();
    }
}

// a list to pick from, the current value shown (its roll marked "its roll", a hand-set one framed in gold); the value
// picked, or -2 when none was
static int ed_combo(const char* label, const char* id, bool changed, const piece* p, int n, int cur, int roll, float w) {
    using namespace ui;
    int picked = -2;
    ImGui::BeginGroup();                                     // new lines keep to the cell's x
    ed_caption(label, changed);
    char shown[48] = "";
    strcpy_s(shown, g_nlook ? "Not known" : "Loading...");   // (the look file is being made: about a second)
    for (int i = 0; i < n; i++) if (p[i].v == cur) strcpy_s(shown, p[i].name);
    if (cur >= 0 && (!strcmp(shown, "Not known") || !strcmp(shown, "Loading..."))) sprintf_s(shown, "Item %d", cur);
    push(BODY);
    ImGui::SetNextItemWidth(w);
    ImGui::PushStyleColor(ImGuiCol_FrameBg, v4(SURF2));
    ImGui::PushStyleColor(ImGuiCol_FrameBgHovered, v4(HOVER));
    ImGui::PushStyleColor(ImGuiCol_Button, v4(SURF2));
    ImGui::PushStyleColor(ImGuiCol_ButtonHovered, v4(HOVER));
    ImGui::PushStyleColor(ImGuiCol_Border, v4(changed ? alpha(GOLD, 0.7f) : LINE));
    ImGui::PushStyleColor(ImGuiCol_Header, v4(alpha(ACCENT, 0.16f)));
    ImGui::PushStyleColor(ImGuiCol_HeaderHovered, v4(HOVER));
    ImGui::PushStyleVar(ImGuiStyleVar_FrameBorderSize, 1.0f);
    bool open = ImGui::BeginCombo(id, shown, ImGuiComboFlags_HeightLarge);
    if (!open && ImGui::IsItemHovered() && ImGui::CalcTextSize(shown).x > w - ImGui::GetFrameHeight() - px(12))
        ImGui::SetTooltip("%s", shown);                      // (a long name cut off in the box)
    if (open) {
        g_list_frame = ImGui::GetFrameCount();
        for (int i = 0; i < n; i++) {
            char item[64];
            sprintf_s(item, p[i].v == roll ? "%s  (its roll)" : "%s", p[i].name);
            if (ImGui::Selectable(item, cur == p[i].v)) picked = p[i].v;
            if (cur == p[i].v) ImGui::SetItemDefaultFocus();   // (the keys start on what it wears, not at the top)
        }
        ImGui::EndCombo();
    }
    ImGui::PopStyleVar();
    ImGui::PopStyleColor(7);
    pop();
    ImGui::EndGroup();
    return picked;
}

// a piece: the bot's own (its roll, or what was set), the game's items to pick from; picking its roll again
// takes the hand-set value away
static void ed_pieces(const char* label, int G, const char* field, const piece* p, int n, float w, bool& dirty) {
    const char* g = ED_GAMES[G].key;
    int over = ed_over(g, field), roll = ed_roll(G, field), cur = over >= 0 ? over : roll;
    char id[48]; sprintf_s(id, "##%s.%s", g, field);
    int v = ed_combo(label, id, over >= 0, p, n, cur, roll, w);
    if (v != -2) ed_set(g, field, v == roll ? -1 : v, dirty);
}

// a colour from the game's palette: the bot's own framed in gold, its roll marked with a dot; picking its roll
// again takes the hand-set value away
static void ed_colors(const char* label, int G, const char* field, const swatch* pal, int n, float w, bool& dirty) {
    using namespace ui;
    const char* g = ED_GAMES[G].key;
    int over = ed_over(g, field), roll = ed_roll(G, field), cur = over >= 0 ? over : roll;
    char cap[64]; sprintf_s(cap, "%s: %s", label, cur >= 0 && cur < n ? pal[cur].name : g_nlook ? "not known" : "loading...");
    ed_caption(cap, over >= 0);
    float s = px(26), gap = px(5);
    int per = (int)((w + gap) / (s + gap));
    if (per < 1) per = 1;
    ImDrawList* dl = ImGui::GetWindowDrawList();
    ImGui::PushID(field);
    for (int i = 0; i < n; i++) {
        if (i % per) ImGui::SameLine(0, gap);
        ImGui::PushID(i);
        ImVec2 p = ImGui::GetCursorScreenPos();
        ImGui::PushItemFlag(ImGuiItemFlags_NoTabStop, i != (cur >= 0 && cur < n ? cur : 0));   // one Tab stop a row (the
        if (ImGui::InvisibleButton("sw", ImVec2(s, s), ImGuiButtonFlags_EnableNav)) ed_set(g, field, i == roll ? -1 : i, dirty);
        ImGui::PopItemFlag();                                // colour it wears), arrows along it: not 30 Tabs a row
        bool hov = ImGui::IsItemHovered();
        dl->AddRectFilled(p, ImVec2(p.x + s, p.y + s), pal[i].col, px(3));
        dl->AddRect(p, ImVec2(p.x + s, p.y + s), hov ? TEXT : IM_COL32(0, 0, 0, 120), px(3));
        if (i == roll)                                       // its roll: a small dot in the corner
            dl->AddCircleFilled(ImVec2(p.x + s - px(6), p.y + px(6)), px(3.5f), IM_COL32(255, 255, 255, 230));
        if (hov) ImGui::SetTooltip(i == roll ? "%s (its roll)" : "%s", pal[i].name);
        if (cur == i)
            dl->AddRect(ImVec2(p.x - 3, p.y - 3), ImVec2(p.x + s + 3, p.y + s + 3), GOLD, px(4), 0, 2.0f);
        if (focus_shown())
            dl->AddRect(ImVec2(p.x - 5, p.y - 5), ImVec2(p.x + s + 5, p.y + s + 5), FOCUS, px(5), 0, 2.0f);
        ImGui::PopID();
    }
    ImGui::PopID();
    ImGui::Dummy(ImVec2(0, px(4)));
}

// the 3D bot (native/bin/models/<game>_<spartan|elite>.mdl from the games' own meshes, tools/make_models.py): Halo: CE
// and Halo 2 in their colours, Halo 3 with its pieces too (maps/_looks/h3.json item numbers -> the model's permutation
// names; Original Experience wears the 2007 "legacy_" meshes, Modern MCC's "mp_" ones), H2A by its customization table's
// sets, Reach and Halo 4 with the pieces their own Armory roll puts on the bot (bot_looks.ini "pieces")
static ImVec4 pal_rgb(const swatch* pal, int n, int i) { return ImGui::ColorConvertU32ToFloat4(pal[i >= 0 && i < n ? i : 0].col); }
static ImVec4 h3_rgb(int i) { return pal_rgb(H3_COL, 30, i); }
static unsigned long long ed_model(bots_panel_env* e, int G, int sp, float yaw, int w, int h) {
    if (!e || !e->render_model || !e->model_has) return 0;
    wchar_t path_rel[64];
    swprintf_s(path_rel, L"models\\%S_%S.mdl", ED_GAMES[G].key, sp == 1 ? "elite" : "spartan");
    wchar_t path[300];
    bin_file(path, 300, path_rel);
    if (GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES) {   // beside the program (the preview)
        GetModuleFileNameW(nullptr, path, 300);
        if (wchar_t* sl = wcsrchr(path, L'\\')) sl[1] = 0;
        wcscat_s(path, path_rel);
    }
    static char buf[24][40];
    mv_pick picks[24];
    int n = 0;
    auto add = [&](const char* region, const char* perm) {
        if (n < 24) { strcpy_s(buf[n], perm); picks[n] = { region, buf[n] }; n++; }
    };
    mv_colors c{};
    ImVec4 pri, sec, det;
    if (G == 0) pri = sec = det = pal_rgb(CE_COL, 18, ed_value(G, "color"));
    else if (G == 1) { pri = pal_rgb(H2_COL, 18, ed_value(G, "primary")); sec = det = pal_rgb(H2_COL, 18, ed_value(G, "secondary")); }
    else if (G >= 3) {                                       // (H2A's 30 are Halo 4's: MCC lists them in linear light)
        const swatch* P = G == 3 ? REACH_COL : H4_COL;
        pri = pal_rgb(P, 30, ed_value(G, "primary")); sec = det = pal_rgb(P, 30, ed_value(G, "secondary"));
    }
    else { pri = h3_rgb(ed_value(G, "primary")); sec = h3_rgb(ed_value(G, "secondary")); det = h3_rgb(ed_value(G, "tertiary")); }
    float under[3] = { 0.07f + 0.10f * sec.x, 0.07f + 0.10f * sec.y, 0.08f + 0.10f * sec.z };
    memcpy(c.armor, &pri, 12); memcpy(c.undersuit, under, 12);
    float visor[3] = { 0.80f, 0.56f, 0.16f }, skin[3] = { 0.24f, 0.21f, 0.19f };
    int tint = G == 3 ? ed_value(G, "visor") : -1;           // Reach: the visor tint its Armory roll gave it
    if (tint >= 0 && tint < 5) memcpy(visor, REACH_VISOR[tint], 12);
    // Halo: CE / Halo 3 Spartan: MCC's visor (Modern; Original wears the default whatever was set by hand)
    int cev = G == 0 ? (g_experience ? ed_value(G, "visor") - 135 : 0) : -1;
    int h3v = G == 2 && sp == 0 ? (g_experience ? ed_value(G, "visor") - 1 : 0) : -1;
    if (cev >= 0 && cev < COUNT(CE_VISOR)) memcpy(visor, CE_VISOR_RGB[cev], 12);
    if (h3v >= 0 && h3v < COUNT(H3_VISOR)) memcpy(visor, H3_VISOR_RGB[h3v], 12);
    memcpy(c.visor, visor, 12); memcpy(c.lights, &det, 12); memcpy(c.skin, skin, 12); memcpy(c.secondary, &sec, 12);
    int h4v = G == 5 ? ed_value(G, "visor") : -1;           // Halo 4: its own visor, front and rim
    if (h4v >= 0 && h4v < 17) {
        memcpy(c.visor, H4_VISOR[h4v], 12); memcpy(c.visor_rim, H4_VISOR[h4v] + 3, 12); c.rim_on = true;
    }
    static char pcs[640];                                    // (Reach, Halo 4: picks point into it until the draw)
    if (G == 0) {                                            // Halo: CE: one cyborg, its colour
        add("cyborg", "__base");
    } else if (G >= 2) {                                     // Halo 3, Reach, H2A, Halo 4: the model's pieces this bot
        // wears, listed as region:permutation by brain/looks.py export_view from the game's customization table (its
        // maps/_looks/<game>_armory.json): Reach's and Halo 4's as botcore rolls them from the game's own Armory
        // (worked out offline, brain/armory.py), Halo 3's and H2A's from their look bytes, the table's indices (both
        // species, MCC's pieces too). Reach's instanced flair (shoulder pads, pouches, helmet attachments) is packed
        // under its piece (tools/model_pack2.py). A piece the map's model lacks (some of MCC's Halo 3 pieces): the
        // region's base piece. None listed (a Halo 4 roll whose pieces botcore has not logged yet): the logo, not a guess
        ed_text(G, "pieces", pcs, sizeof pcs);
        char* next = nullptr;
        for (char* t = strtok_s(pcs, ",", &next); t; t = strtok_s(nullptr, ",", &next)) {
            char* c = strchr(t, ':');
            if (!c) continue;
            *c = 0;
            if (e->model_has(path, t, c + 1)) add(t, c + 1);
            else if (e->model_has(path, t, "base")) add(t, "base");
        }
        if (!n) return 0;
    } else if (G == 1) {                                     // Halo 2: no armor choices, the species and colours
        if (sp == 1) { add("body", "base"); add("head", "base"); add("helmet", "base"); add("lights", "base"); }
        else { add("arms", "base"); add("body", "base"); add("helmet", "base"); add("legs", "base"); }
    }
    return e->render_model(path, picks, n, c, yaw, w, h);
}

// the bot in a game: its 3D model where one is packed (Halo 3), else a picture taken in game
// (native/bin/looks/<name>_<game>_<spartan|elite>.rgba), else the game's logo; drag to turn it. Reach: a button in the
// top right corner shows its other species (Invasion)
static bots_panel_env* g_env;
static float g_yaw = 0.35f;
static ULONGLONG g_turn_after = ~0ULL;   // a backpack picked: the bot turned round to show it once its look comes in (a
                                         // bot_looks.ini newer than this one), not before with the old one on its back
// how close the view frames the bot: 1 the upper torso, Halo 3's armory view, the default, 0 the whole figure
static float g_zoom = 1.0f;
void bots_panel_debug_zoom(float z) { g_zoom = z; }                  // native/panel_preview.cpp
// ------------------------------------------------------------------ the profile view's armor effects. Drawn over the
// 3D bot, on its head (mv_head), with the game's own particle bitmaps (tools/fx_art.py: what Reach's
// objects\characters\spartans\fx\armor_fx effects draw), each particle worked out from the clock alone: Legendary's
// fire (Halo 3's Flaming Head the same), Eternal's (Reach's blue, Halo 4's purple), Heart Attack's winged hearts,
// Pestilence's gas, flies and drips, Inclement Weather's storm cloud and lightning, Birthday Party's confetti (in game
// only on a headshot death; shown bursting)
enum { FX_NONE, FX_FIRE, FX_FIRE_BLUE, FX_FIRE_PURPLE, FX_HEARTS, FX_PESTILENCE, FX_STORM, FX_BIRTHDAY };
static double g_fx_time = -1;                            // the effects' clock (-1: ImGui's); native/panel_preview.cpp
void bots_panel_debug_time(double t) { g_fx_time = t; }  // --time holds it for still renders
static float fx_hash(int i, int k) {                     // 0..1 from two integers
    uint32_t x = (uint32_t)i * 2654435761u ^ (uint32_t)k * 2246822519u;
    x ^= x >> 15; x *= 2654435761u; x ^= x >> 13;
    return (x & 0xFFFFFF) / 16777216.0f;
}
// one sprite: centred at c, w by h, turned by rot (radians), uv0-uv1 of its texture, tinted
static void fx_sprite(ImDrawList* dl, ImTextureID id, ImVec2 c, float w, float h, float rot, ImVec2 uv0, ImVec2 uv1, ImU32 col) {
    float cs = cosf(rot), sn = sinf(rot), hw = w * 0.5f, hh = h * 0.5f;
    float dx[4] = { -hw, hw, hw, -hw }, dy[4] = { -hh, -hh, hh, hh };
    ImVec2 p[4];
    for (int k = 0; k < 4; k++) p[k] = ImVec2(c.x + dx[k] * cs - dy[k] * sn, c.y + dx[k] * sn + dy[k] * cs);
    dl->AddImageQuad(id, p[0], p[1], p[2], p[3], uv0, ImVec2(uv1.x, uv0.y), uv1, ImVec2(uv0.x, uv1.y), col);
}
static ImU32 fx_col(int r, int g, int b, float a) { return IM_COL32(r, g, b, (int)(255 * (a < 0 ? 0 : a > 1 ? 1 : a))); }
// a particle's place in its life: life L seconds, slot i of n spread over it; p 0..1, cyc the life it is in
static float fx_phase(double t, float L, int i, int n, int& cyc) {
    double u = t / L + (double)i / n + fx_hash(i, 77) * 0.37;
    cyc = (int)floor(u);
    return (float)(u - cyc);
}
static void ed_fx(ImDrawList* dl, ImVec2 a, ImVec2 b, int kind) {
    if (kind == FX_NONE || !g_env || !g_env->model_head) return;
    float hd[3];
    g_env->model_head(hd);
    if (hd[2] <= 0) return;
    ImVec2 H(a.x + hd[0], a.y + hd[1]);
    float R = hd[2];
    double t = g_fx_time >= 0 ? g_fx_time : ImGui::GetTime();
    auto tex = [](const char* name) {
        char k[32]; sprintf_s(k, "fx:%s", name);
        wchar_t f[64]; swprintf_s(f, L"art\\fx_%S.rgba", name);
        return texture(k, f);
    };
    const ImVec2 U0(0, 0), U1(1, 1);
    dl->PushClipRect(a, b, true);
    if (kind == FX_FIRE || kind == FX_FIRE_BLUE || kind == FX_FIRE_PURPLE) {   // head_fire: the helmet engulfed
        const tex_entry* fire = tex(kind == FX_FIRE ? "fire" : kind == FX_FIRE_BLUE ? "fire_blue" : "fire_purple");
        const tex_entry* glow = tex("flash");
        if (glow) {
            ImU32 gc = kind == FX_FIRE ? fx_col(255, 130, 40, 0.30f) : kind == FX_FIRE_BLUE ? fx_col(80, 110, 255, 0.30f)
                                                                     : fx_col(190, 60, 255, 0.30f);
            fx_sprite(dl, glow->id, ImVec2(H.x, H.y - R * 0.4f), R * 3.6f, R * 3.6f, 0, U0, U1, gc);
        }
        // tongues licking up off the helmet: born on its surface, stretched tall, rising and narrowing as they burn out;
        // the helmet shows through them
        for (int i = 0; fire && i < 34; i++) {
            int cyc;
            float p = fx_phase(t, 0.8f, i, 34, cyc);
            float th = (fx_hash(i, cyc) * 1.25f - 0.125f) * 3.14159f, rs = fx_hash(i, cyc + 433), rr = fx_hash(i, cyc + 71);
            float bx = H.x + cosf(th) * R * 0.78f, by = H.y - sinf(th) * R * 0.85f + R * 0.15f;   // (the upper shell)
            float x = bx + (H.x - bx) * 0.3f * p + sinf(p * 7.0f + rr * 6.283f) * R * 0.09f;
            float y = by - p * R * 2.4f - p * p * R * 0.8f;
            float s = R * (0.62f + 0.45f * rs) * (1.0f - 0.55f * p);
            float al = (p < 0.1f ? p / 0.1f : 1.0f) * powf(1.0f - p, 1.4f) * 0.8f;
            fx_sprite(dl, fire->id, ImVec2(x, y), s * 0.85f, s * 1.75f, (rr - 0.5f) * 0.5f + sinf(p * 5 + rr * 9) * 0.2f, U0, U1,
                      fx_col(255, 255, 255, al));
        }
    } else if (kind == FX_HEARTS) {                          // cupid_heart: winged hearts rising off the head
        const tex_entry* hearts = tex("hearts");
        for (int i = 0; hearts && i < 7; i++) {
            int cyc;
            float p = fx_phase(t, 2.4f, i, 7, cyc);
            float rx = fx_hash(i, cyc) * 2 - 1, rr = fx_hash(i, cyc + 5);
            float x = H.x + rx * R * 0.85f + sinf(p * 9.0f + rr * 6.283f) * R * 0.25f;
            float y = H.y - R * 0.5f - p * R * 2.8f;
            float pop = p < 0.12f ? 0.4f + 0.6f * p / 0.12f : 1.0f;
            float s = R * 1.0f * pop * (0.8f + 0.35f * rr);
            int cell = (int)(rr * 3) % 3;                    // (three hearts on the sheet)
            ImVec2 u0(cell == 1 ? 0.5f : 0.0f, cell == 2 ? 0.5f : 0.0f);
            fx_sprite(dl, hearts->id, ImVec2(x, y), s, s, sinf(p * 7 + rr * 6.283f) * 0.25f, u0, ImVec2(u0.x + 0.5f, u0.y + 0.5f),
                      fx_col(255, 255, 255, p > 0.7f ? (1 - p) / 0.3f : 1.0f));
        }
    } else if (kind == FX_PESTILENCE) {                      // pestilence_gas, bugs, pestilence_drip from the shoulders
        const tex_entry* smoke = tex("smoke");
        const tex_entry* bugs = tex("bugs");
        for (int i = 0; smoke && i < 10; i++) {
            int cyc;
            float p = fx_phase(t, 3.2f, i, 10, cyc);
            float th = fx_hash(i, cyc) * 6.283f + p * 1.2f, rr = fx_hash(i, cyc + 3);
            float x = H.x + cosf(th) * R * (0.9f + 0.6f * rr), y = H.y + R * 0.6f + sinf(th) * R * 0.5f - p * R * 0.7f;
            fx_sprite(dl, smoke->id, ImVec2(x, y), R * (1.5f + 1.0f * p), R * (1.5f + 1.0f * p), th, U0, U1,
                      fx_col(118, 168, 38, sinf(p * 3.14159f) * 0.5f));
        }
        for (int i = 0; i < 8; i++) {
            int cyc;
            float p = fx_phase(t, 1.3f, i, 8, cyc);
            float side = (i & 1) ? 1.0f : -1.0f, rx = fx_hash(i, cyc) - 0.5f;
            float x = H.x + side * R * (1.15f + rx * 0.5f), y = H.y + R * 1.1f + p * p * R * 2.0f;
            dl->AddCircleFilled(ImVec2(x, y), R * 0.075f * (1 + p * 0.5f), fx_col(150, 205, 50, (p < 0.15f ? p / 0.15f : (1 - p) / 0.85f) * 0.85f), 10);
        }
        for (int i = 0; bugs && i < 14; i++) {
            float sp = 1.6f + fx_hash(i, 1) * 1.8f, tt = (float)t * sp + fx_hash(i, 2) * 6.283f;
            float x = H.x + cosf(tt) * R * (1.0f + 0.6f * fx_hash(i, 3)) + sinf(tt * 2.7f) * R * 0.3f;
            float y = H.y + R * 0.2f + sinf(tt * 1.3f) * R * 0.8f + cosf(tt * 3.1f) * R * 0.18f;
            float fr = (((int)(t * 30) + i) & 1) ? 0.5f : 0.0f;   // (two wing frames)
            fx_sprite(dl, bugs->id, ImVec2(x, y), R * 0.42f, R * 0.42f, tt, ImVec2(fr, 0), ImVec2(fr + 0.5f, 1), IM_COL32(255, 255, 255, 255));
        }
    } else if (kind == FX_STORM) {                           // thunder_cloud above, lightning to the head, crackle
        const tex_entry* smoke = tex("smoke");
        const tex_entry* flash = tex("flash");
        ImVec2 C(H.x, H.y - R * 2.1f);                       // (kept inside the card up close)
        if (C.y < a.y + R * 0.7f) C.y = a.y + R * 0.7f;
        if (C.y > H.y - R * 1.3f) C.y = H.y - R * 1.3f;
        double lu = t / 1.7;                                 // a strike every 1.7 s, some with a second flash
        int lc = (int)floor(lu);
        float lp = (float)(lu - lc);
        bool strike = lp < 0.09f || (fx_hash(lc, 3) > 0.5f && lp > 0.15f && lp < 0.21f);
        // the cloud: a dome of puffs, dark and lit from inside by a strike, a flatter darker belly under it
        for (int i = 0; smoke && i < 16; i++) {
            float u = (fx_hash(i, 11) * 2 - 1), belly = i >= 12 ? 1.0f : 0.0f;
            float ox = u * R * (1.35f - 0.35f * belly), oy = belly * R * 0.3f - (1.0f - u * u) * R * 0.45f * (1 - belly)
                       + (fx_hash(i, 12) - 0.5f) * R * 0.2f;
            float dr = sinf((float)t * (0.45f + 0.4f * fx_hash(i, 13)) + i) * R * 0.08f;
            float sz = R * (belly ? 1.8f : 1.4f + 0.9f * fx_hash(i, 14));
            int lit = strike ? 75 : 0, base = belly ? 30 : 44 + (int)(26 * (1 - fx_hash(i, 16)));
            fx_sprite(dl, smoke->id, ImVec2(C.x + ox + dr, C.y + oy), sz, sz * (belly ? 0.45f : 0.78f), fx_hash(i, 15) * 0.8f - 0.4f,
                      U0, U1, IM_COL32(base + lit, base + 4 + lit, base + 16 + lit, belly ? 215 : 250));
        }
        if (strike) {                                        // the bolt: a jagged line, glowing, with a branch
            ImVec2 pt[9];
            pt[0] = ImVec2(C.x + (fx_hash(lc, 5) - 0.5f) * R * 0.9f, C.y + R * 0.35f);
            pt[8] = ImVec2(H.x + (fx_hash(lc, 6) - 0.5f) * R * 0.6f, H.y - R * 0.9f);
            for (int k = 1; k < 8; k++)
                pt[k] = ImVec2(pt[0].x + (pt[8].x - pt[0].x) * k / 8 + (fx_hash(lc, 7 + k) - 0.5f) * R * 0.42f,
                               pt[0].y + (pt[8].y - pt[0].y) * k / 8);
            ImVec2 br[4] = { pt[3], {}, {}, {} };            // (a fork off the third kink)
            for (int k = 1; k < 4; k++)
                br[k] = ImVec2(br[k - 1].x + (fx_hash(lc, 20 + k) > 0.5f ? 1 : -1) * R * (0.18f + 0.1f * fx_hash(lc, 30 + k)),
                               br[k - 1].y + R * (0.16f + 0.08f * fx_hash(lc, 40 + k)));
            float th = R * 0.05f > 1.5f ? R * 0.05f : 1.5f;
            dl->AddPolyline(pt, 9, IM_COL32(120, 170, 255, 70), 0, th * 6);
            dl->AddPolyline(pt, 9, IM_COL32(170, 205, 255, 150), 0, th * 2.6f);
            dl->AddPolyline(pt, 9, IM_COL32(245, 250, 255, 255), 0, th);
            dl->AddPolyline(br, 4, IM_COL32(150, 190, 255, 110), 0, th * 2.2f);
            dl->AddPolyline(br, 4, IM_COL32(235, 245, 255, 230), 0, th * 0.8f);
            if (flash) {
                fx_sprite(dl, flash->id, C, R * 3.6f, R * 2.4f, 0, U0, U1, fx_col(160, 195, 255, 0.5f));
                fx_sprite(dl, flash->id, pt[8], R * 1.5f, R * 1.5f, 0, U0, U1, fx_col(150, 190, 255, 0.55f));
            }
        }
        for (int i = 0; i < 6; i++) {                        // electric_crackle: short arcs flickering on the helmet
            int fr = (int)(t * 16) + i * 7;
            if (fx_hash(i, fr) < 0.5f) continue;
            float a0 = fx_hash(i, fr + 1) * 6.283f, r0 = R * (0.8f + 0.18f * fx_hash(i, fr + 2));
            ImVec2 arc[5];
            for (int k = 0; k < 5; k++) {
                float an = a0 + k * 0.16f, rk = r0 + ((k & 1) ? R * 0.1f : -R * 0.04f);
                arc[k] = ImVec2(H.x + cosf(an) * rk, H.y + sinf(an) * rk * 0.95f);
            }
            dl->AddPolyline(arc, 5, IM_COL32(120, 170, 255, 90), 0, 4.0f);
            dl->AddPolyline(arc, 5, IM_COL32(200, 230, 255, 240), 0, 1.4f);
        }
    } else if (kind == FX_BIRTHDAY) {                        // confetti: a burst off the head every 2.6 s
        static const ImU32 CONF[8] = { IM_COL32(235, 60, 60, 255), IM_COL32(250, 210, 50, 255), IM_COL32(70, 200, 90, 255),
            IM_COL32(60, 140, 240, 255), IM_COL32(240, 110, 200, 255), IM_COL32(60, 220, 230, 255), IM_COL32(250, 150, 40, 255),
            IM_COL32(240, 240, 240, 255) };
        const float LP = 2.6f;
        int cyc = (int)floor(t / LP);
        float tau = (float)(t - cyc * (double)LP), p = tau / LP;
        const tex_entry* flash = tex("flash");
        if (flash && tau < 0.18f) fx_sprite(dl, flash->id, ImVec2(H.x, H.y - R * 0.5f), R * 2.6f, R * 2.6f, 0, U0, U1, fx_col(255, 240, 200, 0.5f * (1 - tau / 0.18f)));
        for (int i = 0; i < 48; i++) {
            float vx = (fx_hash(i, cyc) * 2 - 1) * R * 2.4f, vy = -(1.2f + 1.6f * fx_hash(i, cyc + 1)) * R * 1.7f;
            float x = H.x + vx * tau * (1 - 0.22f * tau) + sinf(tau * 9 + i) * R * 0.08f * tau;
            float y = H.y - R * 0.6f + vy * tau + 0.5f * R * 4.0f * tau * tau;
            float rot = tau * (4 + 6 * fx_hash(i, cyc + 2)) + i, w = R * 0.16f;
            float h = R * 0.08f * fabsf(cosf(tau * 7 + i)) + R * 0.02f;   // (a strip turning over as it falls)
            float cs = cosf(rot), sn = sinf(rot);
            ImVec2 q[4];
            float dx[4] = { -w, w, w, -w }, dy[4] = { -h, -h, h, h };
            for (int k = 0; k < 4; k++) q[k] = ImVec2(x + (dx[k] * cs - dy[k] * sn) * 0.5f, y + (dx[k] * sn + dy[k] * cs) * 0.5f);
            ImU32 c = CONF[i % 8];
            float al = p < 0.72f ? 1.0f : (1 - p) / 0.28f;
            dl->AddQuadFilled(q[0], q[1], q[2], q[3], (c & 0x00FFFFFF) | ((ImU32)(255 * al) << 24));
        }
    }
    dl->PopClipRect();
}

// the effect the shown bot wears: Reach's Spartan and Halo 4 (Modern: MCC's) by their armor_effect value, Halo 3's
// Spartan by its Flaming Head chest
static int ed_fx_kind(int G, int sp) {
    static const int HR[7] = { FX_NONE, FX_FIRE, FX_FIRE_BLUE, FX_HEARTS, FX_PESTILENCE, FX_STORM, FX_BIRTHDAY };
    static const int H4[7] = { FX_NONE, FX_FIRE, FX_FIRE_PURPLE, FX_HEARTS, FX_PESTILENCE, FX_STORM, FX_BIRTHDAY };
    if (G == 2 && sp == 0) { int ch = ed_value(G, "chest"); return ch == 13 || (ch == 1 && g_experience) ? FX_FIRE : FX_NONE; }
    int v = G == 3 && sp == 0 ? ed_value(G, "armor_effect") : G == 5 && g_experience ? ed_value(G, "armor_effect") : 0;
    return v > 0 && v < 7 ? (G == 3 ? HR[v] : H4[v]) : FX_NONE;
}

static void ed_preview(ImVec2 p0, ImVec2 size, int G, bool& dirty) {
    using namespace ui;
    (void)dirty;
    ImDrawList* dl = ImGui::GetWindowDrawList();
    const char* g = ED_GAMES[G].key;
    // the stage: a lit blue room filling the picture, framed in the bot's primary colour like Halo 3's armory card,
    // its emblem in a ring at the bottom right (brain/emblems.py, emblems/<name>.rgba)
    ImVec2 p1(p0.x + size.x, p0.y + size.y);
    const tex_entry* stage = texture("art:stage", L"art\\stage.rgba");
    if (stage && stage->id) {
        float k = size.x / stage->w > size.y / stage->h ? size.x / stage->w : size.y / stage->h;   // cover, centred
        float uw = size.x / (stage->w * k), uh = size.y / (stage->h * k);
        dl->AddImage(stage->id, p0, p1, ImVec2(0.5f - uw * 0.5f, 0.5f - uh * 0.5f), ImVec2(0.5f + uw * 0.5f, 0.5f + uh * 0.5f));
    } else {
        dl->AddRectFilledMultiColor(p0, p1, IM_COL32(16, 34, 50, 255), IM_COL32(16, 34, 50, 255), IM_COL32(6, 14, 22, 255),
                                    IM_COL32(6, 14, 22, 255));
    }
    ImVec4 frame = G == 0 ? pal_rgb(CE_COL, 18, ed_value(G, "color")) : G == 1 ? pal_rgb(H2_COL, 18, ed_value(G, "primary"))
                 : G == 3 ? pal_rgb(REACH_COL, 30, ed_value(G, "primary")) : G >= 4 ? pal_rgb(H4_COL, 30, ed_value(G, "primary"))
                 : h3_rgb(ed_value(G, "primary"));
    frame.w = 1.0f;
    ImU32 fc = ImGui::ColorConvertFloat4ToU32(frame);
    ImU32 fcd = ImGui::ColorConvertFloat4ToU32(ImVec4(frame.x * 0.55f, frame.y * 0.55f, frame.z * 0.55f, 1.0f));
    float bw = px(7), band = px(64);
    dl->AddRectFilledMultiColor(ImVec2(p0.x, p1.y - band), p1, IM_COL32(0, 0, 0, 0), IM_COL32(0, 0, 0, 0),
                                IM_COL32(0, 0, 0, 200), IM_COL32(0, 0, 0, 200));   // the name plate's shade
    auto bar = [&](float x0, float y0, float x1, float y1, ImU32 col) { dl->AddRectFilled(ImVec2(x0, y0), ImVec2(x1, y1), col); };
    bar(p0.x, p0.y, p1.x, p0.y + bw, fc); bar(p0.x, p1.y - bw, p1.x, p1.y, fc);            // the frame: four bars
    bar(p0.x, p0.y, p0.x + bw, p1.y, fc); bar(p1.x - bw, p0.y, p1.x, p1.y, fc);
    float th = px(1.5f);                                                                    // its inner line, darker
    bar(p0.x + bw, p0.y + bw, p1.x - bw, p0.y + bw + th, fcd); bar(p0.x + bw, p1.y - bw - th, p1.x - bw, p1.y - bw, fcd);
    bar(p0.x + bw, p0.y + bw, p0.x + bw + th, p1.y - bw, fcd); bar(p1.x - bw - th, p0.y + bw, p1.x - bw, p1.y - bw, fcd);
    int sp = ED_GAMES[G].species ? ed_species(G) : 0;
    const char* spn = sp == 1 ? "elite" : "spartan";
    float pad = px(12), top = px(56);
    ImVec2 a(p0.x + pad, p0.y + top), b(p0.x + size.x - pad, p0.y + size.y - px(76));
    // turn it: drag across the picture, or the arrow keys while it has focus; zoom: the mouse wheel over it, or the up
    // and down arrows (scrolling down shows more of it, up comes back to the torso)
    ImGui::SetCursorScreenPos(a);
    nav_button("turn", ImVec2(b.x - a.x, b.y - a.y));
    bool keyed = focus_shown();                              // (its hint then names the keys)
    ImGuiIO& io = ImGui::GetIO();
    if (ImGui::IsItemActive()) g_yaw += io.MouseDelta.x * 0.012f;
    if (ImGui::IsItemHovered() && io.MouseWheel != 0.0f) g_zoom += io.MouseWheel * 0.2f;
    if (ImGui::IsItemFocused()) {                            // (its arrows turn and zoom it: not keyboard navigation's)
        static const ImGuiKey ARROWS[] = { ImGuiKey_LeftArrow, ImGuiKey_RightArrow, ImGuiKey_UpArrow, ImGuiKey_DownArrow };
        for (ImGuiKey k : ARROWS) ImGui::SetKeyOwner(k, ImGui::GetItemID());
        if (ImGui::IsKeyDown(ImGuiKey_LeftArrow)) g_yaw -= 2.0f * io.DeltaTime;
        if (ImGui::IsKeyDown(ImGuiKey_RightArrow)) g_yaw += 2.0f * io.DeltaTime;
        if (ImGui::IsKeyDown(ImGuiKey_UpArrow)) g_zoom += 1.5f * io.DeltaTime;
        if (ImGui::IsKeyDown(ImGuiKey_DownArrow)) g_zoom -= 1.5f * io.DeltaTime;
    }
    g_zoom = g_zoom < 0 ? 0 : g_zoom > 1 ? 1 : g_zoom;
    if (ImGui::IsItemHovered()) ImGui::SetMouseCursor(ImGuiMouseCursor_ResizeEW);
    if (g_env && g_env->model_zoom) g_env->model_zoom(g_zoom);
    if (g_turn_after != ~0ULL && g_look_mtime != g_turn_after) { g_yaw = 2.6f; g_turn_after = ~0ULL; }   // its back;
    if (g_turn_after != ~0ULL && GetTickCount64() - g_look_asked > 3000) g_turn_after = ~0ULL;   // none came: not later
    int fx = ed_fx_kind(G, sp);                              // room above the head for its armor effect
    if (g_env && g_env->model_headroom)
        g_env->model_headroom(fx == FX_STORM ? 0.42f : fx == FX_NONE || fx == FX_PESTILENCE ? 0.0f : 0.22f);
    unsigned long long mv = ed_model(g_env, G, sp, g_yaw, (int)(b.x - a.x), (int)(b.y - a.y));
    wchar_t file[128]; swprintf_s(file, L"looks\\%S_%S_%S.rgba", g_prof[g_edit], g, spn);
    char key[64]; sprintf_s(key, "look:%s:%s:%s", g_prof[g_edit], g, spn);
    const tex_entry* t = mv ? nullptr : texture(key, file);
    if (mv) {                                                // the 3D bot, drawn this frame, its armor effect on it;
        dl->AddImage((ImTextureID)mv, a, b);                 // the hint under its feet
        ed_fx(dl, a, b, fx);
        push(SMALL);
        const char* hint = keyed ? "Arrows to turn and zoom" : "Drag to turn, scroll to zoom";   // (at the left: the
                                                                                              // emblem ring the right)
        dl->AddText(ImVec2(a.x + px(10), b.y + px(2)), TEXT3, hint);
        pop();
    } else if (t && t->id) {                                 // the picture, fitted, centred
        float k = (b.x - a.x) / t->w < (b.y - a.y) / t->h ? (b.x - a.x) / t->w : (b.y - a.y) / t->h;
        float w = t->w * k, h = t->h * k, x = a.x + (b.x - a.x - w) * 0.5f, y = a.y + (b.y - a.y - h) * 0.5f;
        dl->AddImage(t->id, ImVec2(x, y), ImVec2(x + w, y + h));
    } else {                                                 // no picture yet: the logo and the words
        wchar_t lf[64]; swprintf_s(lf, L"art\\%S.rgba", ED_GAMES[G].art);
        char lk[32]; sprintf_s(lk, "art:%s", ED_GAMES[G].art);
        const tex_entry* logo = texture(lk, lf);
        float cy = a.y + (b.y - a.y) * 0.42f;
        if (logo && logo->id) {
            float lw = px(150), lh = lw * logo->h / (float)logo->w;
            dl->AddImage(logo->id, ImVec2((a.x + b.x - lw) * 0.5f, cy - lh * 0.5f), ImVec2((a.x + b.x + lw) * 0.5f, cy + lh * 0.5f),
                         ImVec2(0, 0), ImVec2(1, 1), IM_COL32(255, 255, 255, 70));
        }
        push(SMALL);
        const char* msg = "No picture of this look yet";
        ImVec2 ms = ImGui::CalcTextSize(msg);
        dl->AddText(ImVec2((a.x + b.x - ms.x) * 0.5f, cy + px(70)), TEXT3, msg);
        pop();
    }
    // the corner: which species is shown, and (Reach) the button for the other one
    push(SMALL);
    char head[48];
    int pref = G == 3 ? (ed_over(g, "species") >= 0 ? ed_over(g, "species") : look_get(g_prof[g_edit], g, false, "species")) : sp;
    if (ED_GAMES[G].species) sprintf_s(head, "%s%s", sp == 1 ? "ELITE" : "SPARTAN", G == 3 && sp == pref ? "  -  PREFERRED" : "");
    else strcpy_s(head, "SPARTAN");
    dl->AddText(ImVec2(p0.x + pad, p0.y + px(18)), TEXT2, head);
    pop();
    if (G == 3) {
        const char* lbl = sp == 1 ? "Show Spartan" : "Show Elite";
        push(SMALL);
        float bw = ImGui::CalcTextSize(lbl).x + px(28);
        pop();
        ImGui::SetCursorScreenPos(ImVec2(p0.x + size.x - pad - bw, p0.y + px(10)));
        if (button(lbl, OUTLINE, ImVec2(bw, px(34)), true)) g_edit_view = sp == 1 ? 0 : 1;
        if (ImGui::IsItemHovered()) ImGui::SetTooltip("Invasion puts every player on a side: this is how the bot looks as the other species");
    }
    // the name plate along the bottom (left of the emblem ring)
    push(BODY);
    char plate[32];
    sprintf_s(plate, g_prof_clan[g_edit][0] ? "[%s] %s" : "%s%s", g_prof_clan[g_edit], g_prof[g_edit]);
    ImVec2 ps = ImGui::CalcTextSize(plate);
    float er = px(44);
    float room = size.x - er * 2 - px(40);
    float tx = ps.x < room ? p0.x + px(22) + (room - ps.x) * 0.5f : p0.x + px(22);
    dl->AddText(ImVec2(tx, p0.y + size.y - px(40)), TEXT, plate);
    pop();
    // its emblem in a ring of the frame colour, over the bottom right corner
    wchar_t ef[96]; swprintf_s(ef, L"emblems\\%S.rgba", g_prof[g_edit]);
    char ek[64]; sprintf_s(ek, "emblem:%s", g_prof[g_edit]);
    if (const tex_entry* em = texture(ek, ef)) {
        ImVec2 c(p1.x - er - px(14), p1.y - er - px(14));
        dl->AddCircleFilled(c, er + px(5), fc, 48);
        dl->AddCircleFilled(c, er, IM_COL32(14, 18, 26, 255), 48);
        float r = er * 0.80f;
        dl->AddImage(em->id, ImVec2(c.x - r, c.y - r), ImVec2(c.x + r, c.y + r));
    }
}

static void bot_editor(bots_panel_env& e, bool& changed) {
    using namespace ui;
    looks_load();
    ImGui::SetNextWindowSize(ImVec2(px(1160), px(760)));
    if (!ImGui::BeginPopupModal("Bot editor", nullptr, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize |
                                ImGuiWindowFlags_NoMove | ImGuiWindowFlags_NoScrollbar | ImGuiWindowFlags_NoScrollWithMouse))
        return;
    if (g_edit < 0 || g_edit >= g_nprof) { ImGui::CloseCurrentPopup(); ImGui::EndPopup(); return; }
    bool dirty = false;
    float W = ImGui::GetContentRegionAvail().x;
    ImVec2 top = ImGui::GetCursorPos();
    push(TITLE);
    ImGui::TextUnformatted("Bot profile");
    pop();
    ImGui::SetCursorPos(ImVec2(top.x + W - px(40), top.y));
    bool close = icon_x("edclose", px(40), g_env && g_env->pad ? "Close (B)" : "Close (Esc)");
    ImGui::SetCursorPos(ImVec2(top.x, top.y + px(52)));
    // name and clan tag, kept unique and plain (no commas or semicolons: the file's separators)
    ImGui::PushStyleColor(ImGuiCol_FrameBg, v4(SURF2));
    ImGui::PushStyleColor(ImGuiCol_Border, v4(LINE));
    ImGui::PushStyleVar(ImGuiStyleVar_FrameBorderSize, 1.0f);
    ImGui::BeginGroup();
    caption("Name");
    push(BODY);
    ImGui::SetNextItemWidth(px(300));
    ImGui::InputText("##edname", g_edit_name, sizeof g_edit_name, ImGuiInputTextFlags_CharsNoBlank);
    if (ImGui::IsItemDeactivatedAfterEdit()) {
        bool ok = g_edit_name[0] && !strpbrk(g_edit_name, ",;=|\"");
        for (int i = 0; ok && i < g_nprof; i++) ok = i == g_edit || _stricmp(g_prof[i], g_edit_name) != 0;
        // (custom, Nov 11) nor another pool bot's name (Bot Matchmaking): one name, one bot
        if (ok && _stricmp(g_prof[g_edit], g_edit_name) != 0 && bot_pool_has(g_edit_name)) ok = false;
        if (ok && strcmp(g_prof[g_edit], g_edit_name)) {
            hb_roster& r = *e.roster;                        // the list's bot of that name follows the profile
            for (int i = 0; i < r.n; i++) if (!_stricmp(r.bot[i].name, g_prof[g_edit])) strcpy_s(r.bot[i].name, g_edit_name);
            if (bot_pool_has(g_prof[g_edit])) bot_pool_rename(g_prof[g_edit], g_edit_name);   // (its pool line, saved settings)
            strcpy_s(g_prof[g_edit], g_edit_name);
            dirty = changed = true;
        } else strcpy_s(g_edit_name, g_prof[g_edit]);
    }
    pop();
    ImGui::EndGroup();
    ImGui::SetCursorPos(ImVec2(top.x + px(316), top.y + px(52)));
    ImGui::BeginGroup();
    caption("Clan tag");
    push(BODY);
    ImGui::SetNextItemWidth(px(120));
    ImGui::InputText("##edclan", g_edit_clan, 5, ImGuiInputTextFlags_CharsNoBlank);
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip))
        ImGui::SetTooltip("Up to 4 letters or numbers. Leave it empty for no tag.");
    if (ImGui::IsItemDeactivatedAfterEdit()) {
        bool ok = !strpbrk(g_edit_clan, ",;=[]|");
        if (ok) { strcpy_s(g_prof_clan[g_edit], g_edit_clan); dirty = true; }
        else strcpy_s(g_edit_clan, g_prof_clan[g_edit]);
    }
    pop();
    ImGui::EndGroup();
    ImGui::PopStyleVar();
    ImGui::PopStyleColor(2);
    // (custom, Nov 11) its nameplate, MCC's own card behind its name in MCC's screens and the lobby's list: picked here
    // (its profile's "mcc.nameplate"), else the one drawn from its name. (The clan tag's hint went to its tooltip)
    if (nameplates_count()) {
        ImGui::SetCursorPos(ImVec2(top.x + px(460), top.y + px(52)));
        ImGui::BeginGroup();
        int np = bot_nameplate(g_prof[g_edit]), n = nameplates_count(), k = nameplate_index(np);
        bool set = profile_over_get(g_edit, "mcc.nameplate") > 0;
        ed_caption("Nameplate", set);
        float bh = px(40), nw = bh * 360.0f / 52.0f;
        int pick = -1;
        if (button("<##np", SECONDARY, ImVec2(px(36), bh))) pick = (k - 1 + n) % n;
        if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip)) ImGui::SetTooltip("The nameplate before");
        ImGui::SameLine(0, px(6));
        ImVec2 p = ImGui::GetCursorScreenPos();
        ImGui::Dummy(ImVec2(nw, bh));
        if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip))
            ImGui::SetTooltip("MCC's nameplate %d (%d of %d)%s", np, k + 1, n, set ? ", picked" : ", drawn from its name");
        if (unsigned long long t = nameplate_tex(np, g_make_texture))
            ImGui::GetWindowDrawList()->AddImage((ImTextureID)t, p, ImVec2(p.x + nw, p.y + bh));
        ImGui::SameLine(0, px(6));
        if (button(">##np", SECONDARY, ImVec2(px(36), bh))) pick = (k + 1) % n;
        if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip)) ImGui::SetTooltip("The next nameplate");
        ImGui::SameLine(0, px(10));
        ImGui::BeginDisabled(!set);
        if (button("Its own##np", GHOST, ImVec2(0, bh), true)) { profile_over_set(g_edit, "mcc.nameplate", -1); dirty = true; }
        ImGui::EndDisabled();
        if (ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled | ImGuiHoveredFlags_ForTooltip))
            ImGui::SetTooltip("Back to the nameplate drawn from its name");
        if (pick >= 0) { profile_over_set(g_edit, "mcc.nameplate", nameplate_id_at(pick)); dirty = true; }
        ImGui::EndGroup();
    }
    ImGui::SetCursorPos(ImVec2(top.x, top.y + px(52) + px(74)));
    line(14);
    // the games down the left (logo and title), the bot's picture in the middle, what it wears on the right
    ImVec2 body = ImGui::GetCursorScreenPos();
    float foot = px(64), bh = ImGui::GetWindowPos().y + ImGui::GetWindowSize().y - body.y - foot - px(16);
    float lw = px(236);
    ImDrawList* dl = ImGui::GetWindowDrawList();
    for (int k = 0; k < 6; k++) {
        ImVec2 p(body.x, body.y + k * (bh / 6));
        ImVec2 sz(lw, bh / 6 - px(6));
        ImGui::SetCursorScreenPos(p);
        ImGui::PushID(k);
        if (g_game_to == k) { ImGui::SetKeyboardFocusHere(); g_game_to = -1; }
        if (ImGui::InvisibleButton("game", sz, ImGuiButtonFlags_EnableNav)) { g_edit_game = k; g_edit_view = -1; }
        if (ImGui::IsItemFocused()) {                        // up and down the list within it (ImGui's own move went to
            static const ImGuiKey UP[] = { ImGuiKey_UpArrow, ImGuiKey_GamepadDpadUp, ImGuiKey_GamepadLStickUp };   // the
            static const ImGuiKey DOWN[] = { ImGuiKey_DownArrow, ImGuiKey_GamepadDpadDown, ImGuiKey_GamepadLStickDown };
            for (int d = 0; d < 3; d++) {                    // picker in line with the chosen game); its ends let go
                if (k > 0) ImGui::SetKeyOwner(UP[d], ImGui::GetItemID());
                if (k < 5) ImGui::SetKeyOwner(DOWN[d], ImGui::GetItemID());
                if (k > 0 && ImGui::IsKeyPressed(UP[d])) g_game_to = k - 1;
                if (k < 5 && ImGui::IsKeyPressed(DOWN[d])) g_game_to = k + 1;
            }
        }
        bool hov = ImGui::IsItemHovered(), on = g_edit_game == k, foc = focus_shown();
        ImGui::PopID();
        dl->AddRectFilled(p, ImVec2(p.x + sz.x, p.y + sz.y), on ? alpha(ACCENT, 0.14f) : hov ? HOVER : SURF, px(4));
        dl->AddRect(p, ImVec2(p.x + sz.x, p.y + sz.y), on ? ACCENT : LINE, px(4));
        if (foc)                                             // (outside its own border: the chosen game shows it too)
            dl->AddRect(ImVec2(p.x - 3, p.y - 3), ImVec2(p.x + sz.x + 3, p.y + sz.y + 3), FOCUS, px(6), 0, 2.0f);
        if (on) dl->AddRectFilled(p, ImVec2(p.x + px(4), p.y + sz.y), ACCENT, px(4));
        wchar_t lf[64]; swprintf_s(lf, L"art\\%S.rgba", ED_GAMES[k].art);
        char lk[32]; sprintf_s(lk, "art:%s", ED_GAMES[k].art);
        const tex_entry* logo = texture(lk, lf);
        float iw = px(54), tx = p.x + px(16);
        if (logo && logo->id) {
            float ih = iw * logo->h / (float)logo->w;
            if (ih > sz.y - px(16)) { ih = sz.y - px(16); iw = ih * logo->w / (float)logo->h; }
            dl->AddImage(logo->id, ImVec2(tx, p.y + (sz.y - ih) * 0.5f), ImVec2(tx + iw, p.y + (sz.y + ih) * 0.5f),
                         ImVec2(0, 0), ImVec2(1, 1), on || hov ? IM_COL32_WHITE : IM_COL32(255, 255, 255, 170));
            tx += px(54) + px(12);
        }
        push(BODY);
        ImGui::PushClipRect(p, ImVec2(p.x + sz.x - px(6), p.y + sz.y), true);
        ImVec2 ts = ImGui::CalcTextSize(ED_GAMES[k].name, nullptr, false, p.x + sz.x - px(10) - tx);
        dl->AddText(ImGui::GetFont(), ImGui::GetFontSize(), ImVec2(tx, p.y + (sz.y - ts.y) * 0.5f), on ? TEXT : TEXT2,
                    ED_GAMES[k].name, nullptr, p.x + sz.x - px(10) - tx);
        ImGui::PopClipRect();
        pop();
    }
    if (ImGui::GetFrameCount() - g_list_frame > 1) {         // the pad's shoulders: the game before / after (no list open)
        if (ImGui::IsKeyPressed(ImGuiKey_GamepadL1, false)) g_edit_game = (g_edit_game + 5) % 6, g_edit_view = -1;
        if (ImGui::IsKeyPressed(ImGuiKey_GamepadR1, false)) g_edit_game = (g_edit_game + 1) % 6, g_edit_view = -1;
    }
    int G = g_edit_game;
    const char* g = ED_GAMES[G].key;
    float cx = body.x + lw + px(16), cw = px(380);
    ed_preview(ImVec2(cx, body.y), ImVec2(cw, bh), G, dirty);
    float ox = cx + cw + px(20), ow = body.x + W - ox;
    ImGui::SetCursorScreenPos(ImVec2(ox, body.y));
    ImGui::BeginChild("edpage", ImVec2(ow, bh), ImGuiChildFlags_NavFlattened);   // (Tab goes on into it)
    float w = ImGui::GetContentRegionAvail().x - px(8);
    if (ED_GAMES[G].species) {                               // the games that let a player pick Spartan or Elite
        int over = ed_over(g, "species");
        int pref = over >= 0 ? over : look_get(g_prof[g_edit], g, false, G == 2 ? "model" : "species");
        ed_caption(G == 3 ? "Preferred species" : "Species", over >= 0);
        static const char* SN[2] = { "Spartan", "Elite" };
        int sv = pref == 1 ? 1 : 0;
        if (segmented("species", SN, 2, &sv, w)) {         // picking its rolled species again takes the change away
            ed_set(g, "species", sv == rolled_species(G) ? -1 : sv, dirty);
            g_edit_view = -1;
        }
        if (G == 3) muted("Custom games that let players choose use it. Invasion and Elite game types pick a side for "
                          "everyone: Show Elite or Show Spartan in the picture's corner shows the other look.");
        ImGui::Dummy(ImVec2(0, px(6)));
    }
    if ((G == 3 && ed_species(G) == 0) || G == 5) {          // Reach's Spartans are male or female (about 1 in 5
        // female, editable in the bot profile), Halo 4's too (male unless set here): maps/_looks/<game>.json gender,
        // picking the roll again takes the change away
        int over = ed_over(g, "gender"), roll = look_get(g_prof[g_edit], g, false, "gender") == 1 ? 1 : 0;
        ed_caption("Gender", over >= 0);
        static const char* GN[2] = { "Male", "Female" };
        int gv = over >= 0 ? (over == 1 ? 1 : 0) : roll;
        if (segmented("gender", GN, 2, &gv, w)) ed_set(g, "gender", gv == roll ? -1 : gv, dirty);
        ImGui::Dummy(ImVec2(0, px(6)));
    }
    if (G == 0) ed_colors("Armor color", G, "color", CE_COL, 18, w, dirty);
    if (G == 0 && g_experience) {                            // MCC's visors (the player: "you can choose a visor in
        ImGui::Dummy(ImVec2(0, px(4)));                      // modern for halo ce that needs an option")
        ed_pieces("Visor", G, "visor", CE_VISOR, COUNT(CE_VISOR), (w - px(12)) * 0.5f, dirty);
    }
    if (G == 1) {
        ed_colors("Primary color", G, "primary", H2_COL, 18, w, dirty);
        ed_colors("Secondary color", G, "secondary", H2_COL, 18, w, dirty);
    }
    if (G == 2) {
        bool elite = ed_species(G) == 1;
        float hw = (w - px(12)) * 0.5f;
        ImVec2 r0 = ImGui::GetCursorPos();
        if (!elite) {
            int nh = g_experience ? COUNT(H3_HELMET) : H3_HELMET_ORIGINAL;   // Original: the original pieces only
            int nc = g_experience ? COUNT(H3_CHEST) : H3_CHEST_ORIGINAL;
            int ns = g_experience ? COUNT(H3_SHOULDER) : H3_SHOULDER_ORIGINAL;
            ed_at(r0, 0, 0, hw); ed_pieces("Helmet", G, "helmet", H3_HELMET, nh, hw, dirty);
            ed_at(r0, 1, 0, hw); ed_pieces("Chest", G, "chest", H3_CHEST, nc, hw, dirty);
            ed_at(r0, 0, 1, hw); ed_pieces("Left shoulder", G, "left_shoulder", H3_SHOULDER, ns, hw, dirty);
            ed_at(r0, 1, 1, hw); ed_pieces("Right shoulder", G, "right_shoulder", H3_SHOULDER, ns, hw, dirty);
            // Halo 3's armor effect is a chest, the Flaming Head (MCC's 2007 one in Modern): picked here, the chest
            // follows; None puts its rolled chest back (Mark VI when that roll was a flaming one)
            static const piece H3_FX[] = { {0, "None"}, {13, "Flaming Head"}, {1, "Flaming Head (2007)"} };
            int ch = ed_value(G, "chest"), chr = ed_roll(G, "chest");
            int fx = ch == 13 || (ch == 1 && g_experience) ? ch : 0, fxr = chr == 13 || chr == 1 ? chr : 0;
            ed_at(r0, 0, 2, hw);
            int v = ed_combo("Armor effect", "##h3.fx", fx != fxr, H3_FX, g_experience ? 3 : 2, fx, fxr, hw);
            if (v > 0) ed_set(g, "chest", v == chr ? -1 : v, dirty);
            else if (v == 0) ed_set(g, "chest", fxr ? 0 : -1, dirty);
            if (g_experience) {                              // MCC's pieces (Original: the 2007 arms, legs, no backpack)
                ed_at(r0, 1, 2, hw); ed_pieces("Visor", G, "visor", H3_VISOR, COUNT(H3_VISOR), hw, dirty);
                ed_at(r0, 0, 3, hw); ed_pieces("Arms", G, "arms", H3_ARMS, COUNT(H3_ARMS), hw, dirty);
                ed_at(r0, 1, 3, hw); ed_pieces("Legs", G, "legs", H3_LEGS, COUNT(H3_LEGS), hw, dirty);
                ed_at(r0, 0, 4, hw); ed_pieces("Tech suit", G, "techsuit", H3_SUIT, COUNT(H3_SUIT), hw, dirty);
                int bp = ed_value(G, "backpack");
                ed_at(r0, 1, 4, hw); ed_pieces("Backpack", G, "backpack", H3_BACKPACK, COUNT(H3_BACKPACK), hw, dirty);
                if (ed_value(G, "backpack") != bp) g_turn_after = g_look_mtime;   // (from the front it hardly shows)
                ed_at(r0, 0, 5, hw);
            } else ed_at(r0, 0, 3, hw);
        } else {                                             // the Elite's own slots (maps/_looks/h3.json)
            int ns = g_experience ? COUNT(H3_ELITE) : H3_ELITE_ORIGINAL;
            ed_at(r0, 0, 0, hw); ed_pieces("Helmet", G, "elite_helmet", H3_ELITE, ns, hw, dirty);
            ed_at(r0, 1, 0, hw); ed_pieces("Chest", G, "elite_piece_51", H3_ELITE, ns, hw, dirty);
            ed_at(r0, 0, 1, hw); ed_pieces("Left shoulder", G, "elite_left_shoulder", H3_ELITE, ns, hw, dirty);
            ed_at(r0, 1, 1, hw); ed_pieces("Right shoulder", G, "elite_right_shoulder", H3_ELITE, ns, hw, dirty);
            if (g_experience) {                              // (Original: the 2007 arms and legs, as the Spartan's)
                ed_at(r0, 0, 2, hw); ed_pieces("Arms", G, "elite_piece_52", H3_ELITE_LIMB, COUNT(H3_ELITE_LIMB), hw, dirty);
                ed_at(r0, 1, 2, hw); ed_pieces("Legs", G, "elite_legs", H3_ELITE_LIMB, COUNT(H3_ELITE_LIMB), hw, dirty);
                ed_at(r0, 0, 3, hw);
            } else ed_at(r0, 0, 2, hw);
        }
        ImGui::Dummy(ImVec2(0, px(6)));
        ed_colors("Primary color", G, "primary", H3_COL, 30, w, dirty);
        ed_colors("Secondary color", G, "secondary", H3_COL, 30, w, dirty);
        ed_colors("Detail color", G, "tertiary", H3_COL, 30, w, dirty);
    }
    if (G == 4 && ed_species(G) == 1) {                      // its Elite: the same, by the Elite's own entries in the
        // customization table (helmet and chest 4-6, arms and legs 3-5; maps/_looks/h2a.json)
        static const piece SET[] = { {4, "Combat"}, {5, "Outrider"}, {6, "Invader"} };
        static const piece LIMB[] = { {3, "Combat"}, {4, "Outrider"}, {5, "Invader"} };
        if (!g_experience) {
            ed_pieces("Armor set", G, "elite_helmet", SET, 3, w, dirty);
            int v = ed_over(g, "elite_helmet");
            if (ed_over(g, "elite_chest") != v) ed_set(g, "elite_chest", v, dirty);
            static const char* LIMBS[2] = { "elite_arms", "elite_legs" };
            for (const char* k : LIMBS) if (ed_over(g, k) != (v < 0 ? -1 : v - 1)) ed_set(g, k, v < 0 ? -1 : v - 1, dirty);
            muted("Original Experience wears a set whole, as Halo 2: Anniversary shipped.");
        } else {
            float hw = (w - px(12)) * 0.5f;
            ImVec2 r0 = ImGui::GetCursorPos();
            ed_at(r0, 0, 0, hw); ed_pieces("Helmet", G, "elite_helmet", SET, 3, hw, dirty);
            ed_at(r0, 1, 0, hw); ed_pieces("Chest", G, "elite_chest", SET, 3, hw, dirty);
            ed_at(r0, 0, 1, hw); ed_pieces("Arms", G, "elite_arms", LIMB, 3, hw, dirty);
            ed_at(r0, 1, 1, hw); ed_pieces("Legs", G, "elite_legs", LIMB, 3, hw, dirty);
            ed_at(r0, 0, 2, hw);
            ImGui::Dummy(ImVec2(0, 0));                     // (an item where the cursor went: ImGui asserts without)
        }
    } else if (G == 4) {                                     // Halo 2: Anniversary: whole sets (Original) or mixed
        static const char* PART[6] = { "helmet", "chest", "shoulder_a", "shoulder_b", "forearms", "legs" };
        static const char* PARTN[6] = { "Helmet", "Chest", "Left shoulder", "Right shoulder", "Forearms", "Legs" };
        if (!g_experience) {
            ed_pieces("Armor set", G, "helmet", H2A_SET, 3, w, dirty);
            int v = ed_over(g, "helmet");
            for (int k = 1; k < 6; k++) if (ed_over(g, PART[k]) != v) ed_set(g, PART[k], v, dirty);
            muted("Original Experience wears a set whole, as Halo 2: Anniversary shipped.");
        } else {
            float hw = (w - px(12)) * 0.5f;
            ImVec2 r0 = ImGui::GetCursorPos();
            static const piece* LIST[6] = { H2A_HELMET, H2A_CHEST, H2A_SHOULDER, H2A_SHOULDER, H2A_LIMB, H2A_LIMB };
            static const int LISTN[6] = { COUNT(H2A_HELMET), COUNT(H2A_CHEST), COUNT(H2A_SHOULDER), COUNT(H2A_SHOULDER),
                                          COUNT(H2A_LIMB), COUNT(H2A_LIMB) };
            for (int k = 0; k < 6; k++) { ed_at(r0, k % 2, k / 2, hw); ed_pieces(PARTN[k], G, PART[k], LIST[k], LISTN[k], hw, dirty); }
            ed_at(r0, 0, 3, hw);
            ImGui::Dummy(ImVec2(0, 0));
        }
    }
    if (G == 3 || G == 5) {                                  // Reach, Halo 4: each piece from the game's own Armory (its
        // roll, or picked here: laid over the roll by its table index), the Original values first (look_names.h)
        float hw = (w - px(12)) * 0.5f;
        ImVec2 r0 = ImGui::GetCursorPos();
        auto n_of = [](int all, int original) { return g_experience ? all : original; };
        if (G == 3 && ed_species(G) == 1) {                  // its Elite: one armor set
            ed_pieces("Armor", G, "elite_armor", ED_REACH_ELITE_ARMOR, COUNT(ED_REACH_ELITE_ARMOR), w, dirty);
        } else if (G == 3) {
            ed_at(r0, 0, 0, hw); ed_pieces("Helmet", G, "helmet", ED_REACH_HELMET, n_of(COUNT(ED_REACH_HELMET), ED_REACH_HELMET_ORIGINAL), hw, dirty);
            ed_at(r0, 1, 0, hw); ed_pieces("Chest", G, "chest", ED_REACH_CHEST, n_of(COUNT(ED_REACH_CHEST), ED_REACH_CHEST_ORIGINAL), hw, dirty);
            ed_at(r0, 0, 1, hw); ed_pieces("Left shoulder", G, "left_shoulder", ED_REACH_LEFT_SHOULDER, COUNT(ED_REACH_LEFT_SHOULDER), hw, dirty);
            ed_at(r0, 1, 1, hw); ed_pieces("Right shoulder", G, "right_shoulder", ED_REACH_RIGHT_SHOULDER, COUNT(ED_REACH_RIGHT_SHOULDER), hw, dirty);
            ed_at(r0, 0, 2, hw); ed_pieces("Wrist", G, "wrist", ED_REACH_WRIST, COUNT(ED_REACH_WRIST), hw, dirty);
            ed_at(r0, 1, 2, hw); ed_pieces("Utility", G, "utility", ED_REACH_UTILITY, n_of(COUNT(ED_REACH_UTILITY), ED_REACH_UTILITY_ORIGINAL), hw, dirty);
            ed_at(r0, 0, 3, hw); ed_pieces("Knee guards", G, "knees", ED_REACH_KNEES, COUNT(ED_REACH_KNEES), hw, dirty);
            ed_at(r0, 1, 3, hw); ed_pieces("Visor", G, "visor", ED_REACH_VISOR, COUNT(ED_REACH_VISOR), hw, dirty);
            ed_at(r0, 0, 4, hw); ed_pieces("Armor effect", G, "armor_effect", ED_REACH_ARMOR_EFFECT, COUNT(ED_REACH_ARMOR_EFFECT), hw, dirty);
            ed_at(r0, 0, 5, hw);
            ImGui::Dummy(ImVec2(0, 0));
        } else {
            ed_at(r0, 0, 0, hw); ed_pieces("Helmet", G, "helmet", ED_H4_HELMET, n_of(COUNT(ED_H4_HELMET), ED_H4_HELMET_ORIGINAL), hw, dirty);
            ed_at(r0, 1, 0, hw); ed_pieces("Chest", G, "chest", ED_H4_CHEST, COUNT(ED_H4_CHEST), hw, dirty);
            ed_at(r0, 0, 1, hw); ed_pieces("Left shoulder", G, "left_shoulder", ED_H4_LEFT_SHOULDER, COUNT(ED_H4_LEFT_SHOULDER), hw, dirty);
            ed_at(r0, 1, 1, hw); ed_pieces("Right shoulder", G, "right_shoulder", ED_H4_RIGHT_SHOULDER, COUNT(ED_H4_RIGHT_SHOULDER), hw, dirty);
            ed_at(r0, 0, 2, hw); ed_pieces("Forearms", G, "arms", ED_H4_ARMS, COUNT(ED_H4_ARMS), hw, dirty);
            ed_at(r0, 1, 2, hw); ed_pieces("Legs", G, "legs", ED_H4_LEGS, COUNT(ED_H4_LEGS), hw, dirty);
            ed_at(r0, 0, 3, hw); ed_pieces("Visor", G, "visor", ED_H4_VISOR, COUNT(ED_H4_VISOR), hw, dirty);
            if (g_experience) {                              // (MCC added Halo 4's armor effects: Modern only)
                ed_at(r0, 1, 3, hw);
                ed_pieces("Armor effect", G, "armor_effect", ED_H4_ARMOR_EFFECT, COUNT(ED_H4_ARMOR_EFFECT), hw, dirty);
            }
            ed_at(r0, 0, 4, hw);
            ImGui::Dummy(ImVec2(0, 0));
        }
        ImGui::Dummy(ImVec2(0, px(6)));
        ed_colors("Primary color", G, "primary", G == 3 ? REACH_COL : H4_COL, 30, w, dirty);
        ed_colors("Secondary color", G, "secondary", G == 3 ? REACH_COL : H4_COL, 30, w, dirty);
        ed_caption("Its roll", ed_over(g, "seed") > 0);
        muted(G == 3 ? "Pieces not changed here come from Halo: Reach's Armory, the same every match."
                     : "Pieces not changed here come from Halo 4's Armory, the same every match.");
        ImGui::Dummy(ImVec2(0, px(6)));
        int salt = ed_over(g, "seed");
        if (button("New look", SECONDARY, ImVec2(px(180), px(40)))) ed_set(g, "seed", salt < 0 ? 1 : salt + 1, dirty);
        ImGui::SameLine(0, px(8));
        ImGui::BeginDisabled(salt <= 0);
        if (button("Its first look", GHOST, ImVec2(px(180), px(40)))) ed_set(g, "seed", -1, dirty);
        ImGui::EndDisabled();
    }
    ImGui::EndChild();
    // footer: this game back to the roll, error, done
    ImGui::SetCursorScreenPos(ImVec2(body.x, body.y + bh + px(16)));
    static const char* KEYS[] = { "species", "color", "primary", "secondary", "tertiary", "helmet", "chest",
        "left_shoulder", "right_shoulder", "elite_piece_51", "elite_piece_52", "elite_piece_54", "elite_helmet",
        "elite_left_shoulder", "elite_right_shoulder", "elite_legs", "shoulder_a",
        "shoulder_b", "forearms", "legs", "seed", "model", "gender", "elite_chest", "elite_arms", "wrist", "utility",
        "knees", "visor", "elite_armor", "arms", "armor_effect", "techsuit", "backpack" };
    bool any = false;
    for (const char* k : KEYS) any |= ed_over(g, k) >= 0;
    ImGui::BeginDisabled(!any);
    if (button("Back to its roll", GHOST, ImVec2(px(220), px(44)))) {
        for (const char* k : KEYS) if (ed_over(g, k) >= 0) ed_set(g, k, -1, dirty);
        g_edit_view = -1;
    }
    ImGui::EndDisabled();
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled))
        ImGui::SetTooltip(any ? "Undo every change in this game: the bot wears what it was rolled" : "Nothing changed in this game");
    if (g_edit_failed) {
        ImGui::SameLine(0, px(16));
        push(SMALL);
        ImGui::PushStyleColor(ImGuiCol_Text, v4(DANGER));
        ImGui::AlignTextToFramePadding();
        ImGui::TextUnformatted("Couldn't save to native\\bin\\bot_profiles.ini. Check it isn't read-only or open elsewhere.");
        ImGui::PopStyleColor();
        pop();
    }
    ImGui::SetCursorScreenPos(ImVec2(body.x + W - px(170), body.y + bh + px(16)));
    if (button("Done", PRIMARY, ImVec2(px(170), px(44)))) close = true;
    if (dirty) {
        g_edit_failed = !profiles_save();
        if (!g_edit_failed) looks_refresh(false);            // the view's rolled looks follow (brain/looks.py)
    }
    if (close || (esc_pressed() && !ImGui::IsAnyItemActive())) {
        g_edit = -1;
        ImGui::CloseCurrentPopup();
    }
    ImGui::EndPopup();
}

static void open_editor(int i) {
    g_edit = i;
    g_edit_view = -1;
    g_edit_failed = false;
    g_turn_after = ~0ULL;
    strcpy_s(g_edit_name, g_prof[i]);
    strcpy_s(g_edit_clan, g_prof_clan[i]);
    ImGui::OpenPopup("Bot editor");
}
void bots_panel_debug_view(int species) { g_edit_view = species; }                       // native/panel_preview.cpp
void bots_panel_debug_yaw(float yaw) { g_yaw = yaw; }
void bots_panel_debug_looks() { looks_refresh(true); g_look_check = g_look_mtime = 0; looks_load(); }   // (waits)
void bots_panel_debug_edit(int i, int game) { if (i >= 0 && i < g_nprof) { g_edit = i; g_edit_game = game;
    strcpy_s(g_edit_name, g_prof[i]); strcpy_s(g_edit_clan, g_prof_clan[i]); } }   // native/panel_preview.cpp

// ------------------------------------------------------------------ the lobby's bot card (custom, Nov 11)
// A bot picked in MY GAME SESSION (overlay.cpp: its row, then PLAYER DETAILS), shown as MCC's Player Details screen
// shows a player: PLAYER DETAILS over its name and clan tag, its emblem, what it plays as (difficulty, play style,
// team, whether Bot Matchmaking keeps that), its difficulty as the rank in the top right, and the bot itself in 3D in
// the lobby's game (the bot editor's model, turning; drag to turn it). Back, Esc or the pad's B closes it. The owner:
// "they can become inspectable, seeing their armor rank etc". Laid out on MCC's 1920x1080 page from his Player Details
// screenshot. A bot with no profile gets one (profile_ensure: its look as it is) so its look can be read.
static char g_card_name[16];
static int g_card_prof = -1;
static float g_card_yaw = 0.6f;
static bool g_card_drag = false;
bool bot_card(bots_panel_env& e, const hb_bot& b) {
    using namespace ui;
    s = e.scale; font = e.f_body;
    g_make_texture = e.make_texture;
    g_env = &e;
    if (_stricmp(g_card_name, b.name) != 0) {
        strcpy_s(g_card_name, b.name);
        g_card_prof = profile_ensure(b.name);
        g_card_yaw = 0.6f;
    }
    looks_load();
    ImGuiIO& io = ImGui::GetIO();
    ImGui::SetNextWindowPos(ImVec2(0, 0));
    ImGui::SetNextWindowSize(io.DisplaySize);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0, 0));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowBorderSize, 0.0f);
    ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0.02f, 0.05f, 0.08f, 0.97f));
    ImGui::Begin("##bot_card", nullptr, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove |
                 ImGuiWindowFlags_NoScrollbar | ImGuiWindowFlags_NoScrollWithMouse | ImGuiWindowFlags_NoSavedSettings);
    ImDrawList* dl = ImGui::GetWindowDrawList();
    ui_page P = mcc_content(io.DisplaySize.x, io.DisplaySize.y);
    auto at = [&](float x, float y) { return ImVec2(P.x0 + x * P.s, P.y0 + y * P.s); };
    auto text = [&](float x, float y, float size, ImU32 col, const char* t) {
        dl->AddText(font, size * P.s, at(x, y), col, t);
    };
    auto text_r = [&](float x1, float y, float size, ImU32 col, const char* t) {       // right-aligned at x1
        ImVec2 ts = font->CalcTextSizeA(size * P.s, 1e9f, 0, t);
        dl->AddText(font, size * P.s, ImVec2(at(x1, y).x - ts.x, at(x1, y).y), col, t);
    };
    const ImU32 CAP = IM_COL32(110, 182, 226, 255), VAL = IM_COL32(236, 242, 247, 255);
    // a soft light from the upper left over the dark, as MCC's menus sit on their backdrop
    dl->AddRectFilledMultiColor(at(0, 0), at(1920, 1080), IM_COL32(18, 40, 58, 180), IM_COL32(6, 16, 26, 120),
                                IM_COL32(2, 6, 10, 200), IM_COL32(8, 20, 32, 160));
    int tier = b.tier < HB_TIERS ? b.tier : 3;
    // the name, its clan tag before it as MCC writes one
    const char* clan = profile_clan_of(b.name);
    char title[32];
    sprintf_s(title, clan[0] ? "[%s] %s" : "%s%s", clan, b.name);
    text(88, 44, 21, CAP, "PLAYER DETAILS");
    text(86, 70, 52, VAL, title);
    // its emblem (the one MCC shows for it), large
    if (unsigned long long em = bot_emblem(b.name, e.make_texture))
        dl->AddImage((ImTextureID)em, at(140, 158), at(250, 268));
    else {
        dl->AddRectFilled(at(140, 158), at(250, 268), IM_COL32(16, 26, 36, 230));
        dl->AddRect(at(140, 158), at(250, 268), LINE, 0, 0, 1.5f);
    }
    // what it plays as
    int st_tier = -1, st_style = -1;
    bool saved = bot_pool_saved_of(b.name, &st_tier, &st_style);
    float y = 152;
    auto field = [&](const char* cap, const char* val, ImU32 col) {
        text(315, y, 19, CAP, cap);
        dl->AddLine(at(315, y + 25), at(560, y + 25), alpha(CAP, 0.6f), 1.0f);
        text(315, y + 30, 23, col, val);
        y += 70;
    };
    // (custom, Nov 11) its MCC rank, as MCC's Player Details shows a player's: "Tour 6, Level 26", the rank's name, the
    // badge (bot_rank: by its difficulty)
    if (ranks_count()) {
        int rt, rl;
        bot_rank(b.name, tier, &rt, &rl);
        text(315, y, 19, CAP, "CURRENT LEVEL");
        dl->AddLine(at(315, y + 25), at(560, y + 25), alpha(CAP, 0.6f), 1.0f);
        char lv[40];
        if (rl) sprintf_s(lv, "Tour %d, Level %d", rt, rl);
        else sprintf_s(lv, "Tour %d", rt);
        text(315, y + 30, 23, VAL, lv);
        text(315, y + 58, 21, TEXT2, rl ? rank_level_name(rl) : "The top rank");
        rank_badge(dl, at(610, y + 46), 88 * P.s, rt, rl);
        y += 100;
    }
    field("DIFFICULTY", TIER_NAME[tier], TIER_COL[tier]);
    field("PLAY STYLE", STYLE_NAME[b.style < HB_STYLES ?b.style : HB_STYLE_ANY], VAL);
    char team[24];
    sprintf_s(team, hb_panel_firefight ? "Your team" : "%s Team", TEAM_NAME[b.team < HB_TEAMS_MAX ? b.team : 0]);
    field("TEAM", team, hb_panel_firefight ? VAL : TEAM_COL[b.team < HB_TEAMS_MAX ? b.team : 0]);
    field("BOT MATCHMAKING", saved ? "Keeps this difficulty and style" : "Takes the lobby's difficulty", TEXT2);
    int np = bot_nameplate(b.name);                          // (custom, Nov 11) its nameplate, MCC's card, with its name
    if (unsigned long long npt = np > 0 ? nameplate_tex(np, e.make_texture) : 0) {
        text(315, y, 19, CAP, "NAMEPLATE");
        dl->AddLine(at(315, y + 25), at(560, y + 25), alpha(CAP, 0.6f), 1.0f);
        ImVec2 n0 = at(315, y + 34), n1 = at(315 + 332, y + 34 + 48);
        ImU32 tc = TEAM_COL[b.team < HB_TEAMS_MAX ? b.team : 0];
        ImU32 tint = nameplate_team(np) ? IM_COL32((tc & 255) * 70 / 100 + 76, ((tc >> 8) & 255) * 70 / 100 + 76,
                                                   ((tc >> 16) & 255) * 70 / 100 + 76, 255) : IM_COL32(255, 255, 255, 255);
        dl->AddImage((ImTextureID)npt, n0, n1, ImVec2(0, 0), ImVec2(1, 1), tint);
        if (unsigned long long em = bot_emblem(b.name, e.make_texture))
            dl->AddImage((ImTextureID)em, at(315 + 9, y + 34 + 7), at(315 + 43, y + 34 + 41));
        char ct[12];
        sprintf_s(ct, clan[0] ? "[%s]" : "[ ]", clan);
        dl->AddText(font, 16 * P.s, at(315 + 57, y + 34 + 6), IM_COL32(222, 228, 234, 235), ct);
        dl->AddText(font, 22 * P.s, at(315 + 56, y + 34 + 21), IM_COL32(0, 0, 0, 170), b.name);
        dl->AddText(font, 22 * P.s, at(315 + 55, y + 34 + 20), VAL, b.name);
    }
    // the difficulty as its rank, top right: a ring in the tier's colour with its chevrons
    text_r(1730, 52, 21, CAP, "DIFFICULTY RANK");
    text_r(1730, 80, 27, VAL, TIER_NAME[tier]);
    ImVec2 rc = at(1774, 80);
    dl->AddCircle(rc, 30 * P.s, TIER_COL[tier], 48, 3.0f * P.s);
    dl->AddCircleFilled(rc, 27 * P.s, IM_COL32(8, 16, 26, 230), 48);
    chevrons(dl, rc, tier, P.s / s * 1.2f);
    // the bot in 3D in the lobby's game, turning (drag to turn it)
    static const int G_OF_TITLE[9] = { 5, 0, 1, 2, 5, 3, 4, 5, 2 };     // (title: 1 CE .. 7 Halo 4, 8 ODST)
    int G = G_OF_TITLE[e.title >= 0 && e.title < 9 ? e.title : 7];
    ImVec2 m0 = at(960, 150), m1 = at(1840, 1010);
    ImGui::SetCursorScreenPos(m0);
    ImGui::InvisibleButton("##turn", ImVec2(m1.x - m0.x, m1.y - m0.y));
    if (ImGui::IsItemActive()) { g_card_yaw += io.MouseDelta.x * 0.012f; g_card_drag = true; }
    else { g_card_yaw += io.DeltaTime * 0.35f; g_card_drag = false; }
    if (ImGui::IsItemHovered()) ImGui::SetMouseCursor(ImGuiMouseCursor_ResizeEW);
    unsigned long long mv = 0;
    int keep_edit = g_edit, keep_view = g_edit_view;
    bool have_look = g_card_prof >= 0 && look_field(g_prof[g_card_prof], ED_GAMES[G].key, false, G >= 2 ? "pieces" : "primary");
    if (have_look) {
        g_edit = g_card_prof;
        g_edit_view = -1;
        if (e.model_zoom) e.model_zoom(0.0f);                // (the whole figure)
        if (e.model_headroom) e.model_headroom(0.0f);
        int sp = ED_GAMES[G].species ? ed_species(G) : 0;
        mv = ed_model(&e, G, sp, g_card_yaw, (int)(m1.x - m0.x), (int)(m1.y - m0.y));
    }
    g_edit = keep_edit;
    g_edit_view = keep_view;
    if (mv) dl->AddImage((ImTextureID)mv, m0, m1);
    else {
        const char* msg = g_card_prof < 0 ? "No room for another profile"
                        : have_look ? "No 3D view of this look in this game yet" : "Getting its look ready...";
        ImVec2 ts = font->CalcTextSizeA(22 * P.s, 1e9f, 0, msg);
        dl->AddText(font, 22 * P.s, ImVec2((m0.x + m1.x - ts.x) * 0.5f, (m0.y + m1.y) * 0.5f), TEXT3, msg);
    }
    text(102, 930, 18, TEXT3, "Its armor, colours and clan tag: the BOTS panel, Settings.");
    // Back, as MCC's footer buttons
    ImVec2 b0 = at(102, 984), b1 = at(190, 1024);
    ImGui::SetCursorScreenPos(b0);
    bool back = ImGui::InvisibleButton("##back", ImVec2(b1.x - b0.x, b1.y - b0.y));
    bool hov = ImGui::IsItemHovered();
    dl->AddRectFilled(b0, b1, hov ? IM_COL32(60, 96, 120, 240) : IM_COL32(28, 46, 60, 230));
    dl->AddRect(b0, b1, hov ? IM_COL32(200, 230, 245, 255) : IM_COL32(120, 150, 170, 220), 0, 0, 1.5f);
    ImVec2 bs = font->CalcTextSizeA(22 * P.s, 1e9f, 0, "Back");
    dl->AddText(font, 22 * P.s, ImVec2((b0.x + b1.x - bs.x) * 0.5f, (b0.y + b1.y - bs.y) * 0.5f), VAL, "Back");
    ImGui::End();
    ImGui::PopStyleColor();
    ImGui::PopStyleVar(2);
    if (back || esc_pressed()) { g_card_name[0] = 0; return false; }
    return true;
}

// (Nov 17, the owner's Halo: Reach roster pictures: a player picked in the list shows their Spartan) a bot's own Reach
// figure for Project Noble's player card, drawn as bot_card draws it: its Armory roll's pieces and colours, the whole
// figure, turned to yaw. A bot with no profile gets one (profile_ensure), as on the card. 0: no look yet or no 3D view
unsigned long long bot_figure(bots_panel_env& e, const char* name, float yaw, int w, int h) {
    g_make_texture = e.make_texture;
    g_env = &e;
    int prof = profile_ensure(name);
    looks_load();
    if (prof < 0 || !look_field(g_prof[prof], ED_GAMES[3].key, false, "pieces")) return 0;
    int keep_edit = g_edit, keep_view = g_edit_view;
    g_edit = prof;
    g_edit_view = -1;
    if (e.model_zoom) e.model_zoom(0.0f);
    if (e.model_headroom) e.model_headroom(0.0f);
    unsigned long long mv = ed_model(&e, 3, ED_GAMES[3].species ? ed_species(3) : 0, yaw, w, h);
    g_edit = keep_edit;
    g_edit_view = keep_view;
    return mv;
}

// (Nov 19, the owner: "Do the in game cards first") the player's own Spartan: their configuration as they last joined
// a Halo: Reach match (reach.cpp my_look_reach.txt: colours, body, visor), wearing what Project Noble's Armory has
// equipped (armory.cpp; an item being looked at in the Armory tried on, an Elite armor one on the Elite), the pieces
// worked out from the customization table as brain/armory.py pieces does
static unsigned long long person_dressed(bots_panel_env& e, const char* name, float yaw, int w, int h) {
    armory_load();
    uint8_t cfg[0xA0];
    char who[64] = "";
    if (!armory_dressed(cfg, who, sizeof who) || (name && who[0] && _stricmp(name, who))) return 0;
    int t = armory_trying();
    bool elite = t >= 0 && armory_items()[t].slot == "elite_armor";
    wchar_t path[300];
    const wchar_t* rel = elite ? L"models\\reach_elite.mdl" : L"models\\reach_spartan.mdl";
    bin_file(path, 300, rel);
    if (GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES) {   // beside the program (the preview), as ed_model
        GetModuleFileNameW(nullptr, path, 300);
        if (wchar_t* sl = wcsrchr(path, L'\\')) sl[1] = 0;
        wcscat_s(path, rel);
    }
    const char *region[24], *perm[24];
    int body = elite ? 2 : cfg[0x4C] == 1 ? 1 : 0;      // (reach.json: the body byte, 1 taken as female)
    int np = armory_pieces(cfg, body, region, perm, 24);
    static char buf[24][2][40];
    mv_pick picks[24];
    int n = 0;
    for (int k = 0; k < np; k++) {
        const char* use = e.model_has(path, region[k], perm[k]) ? perm[k] : e.model_has(path, region[k], "base") ? "base" : nullptr;
        if (!use) continue;
        strcpy_s(buf[n][0], region[k]); strcpy_s(buf[n][1], use);
        picks[n] = { buf[n][0], buf[n][1] };
        n++;
    }
    if (!n) return 0;
    mv_colors c{};
    ImVec4 pri = pal_rgb(REACH_COL, 30, cfg[0x49]), sec = pal_rgb(REACH_COL, 30, cfg[0x4A]);
    float under[3] = { 0.07f + 0.10f * sec.x, 0.07f + 0.10f * sec.y, 0.08f + 0.10f * sec.z };
    float skin[3] = { 0.24f, 0.21f, 0.19f };
    memcpy(c.armor, &pri, 12); memcpy(c.secondary, &sec, 12); memcpy(c.lights, &sec, 12);
    memcpy(c.undersuit, under, 12); memcpy(c.skin, skin, 12);
    memcpy(c.visor, REACH_VISOR[cfg[0x4B] < 5 ? cfg[0x4B] : 0], 12);
    if (e.model_zoom) e.model_zoom(0.0f);
    if (e.model_headroom) e.model_headroom(0.0f);
    return e.render_model(path, picks, n, c, yaw, w, h);
}

// a person's Spartan for the same card: the player's own (person_dressed); anyone else, or before the player's look
// was ever read, Reach's default Spartan (each region's "default" piece, as the bots' looks name it) in Steel with the
// gold visor
unsigned long long person_figure(bots_panel_env& e, const char* name, float yaw, int w, int h) {
    if (!e.render_model || !e.model_has) return 0;
    if (unsigned long long mine = person_dressed(e, name, yaw, w, h)) return mine;
    wchar_t path[300];
    bin_file(path, 300, L"models\\reach_spartan.mdl");
    if (GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES) {   // beside the program (the preview), as ed_model
        GetModuleFileNameW(nullptr, path, 300);
        if (wchar_t* sl = wcsrchr(path, L'\\')) sl[1] = 0;
        wcscat_s(path, L"models\\reach_spartan.mdl");
    }
    static const char* PCS[8][2] = { {"arms", "default"}, {"body", "default"}, {"head", "default"}, {"decals", "default"},
                                     {"flair_left_shoulder", "default"}, {"flair_right_shoulder", "default"},
                                     {"flair_chest_a", "default"}, {"flair_knees", "default"} };
    mv_pick picks[8];
    int n = 0;
    for (auto& p : PCS) {
        if (e.model_has(path, p[0], p[1])) picks[n++] = { p[0], p[1] };
        else if (e.model_has(path, p[0], "base")) picks[n++] = { p[0], "base" };
    }
    if (!n) return 0;
    mv_colors c{};
    ImVec4 steel = pal_rgb(REACH_COL, 30, 0);
    float under[3] = { 0.07f + 0.10f * steel.x, 0.07f + 0.10f * steel.y, 0.08f + 0.10f * steel.z };
    float skin[3] = { 0.24f, 0.21f, 0.19f };
    memcpy(c.armor, &steel, 12); memcpy(c.secondary, &steel, 12); memcpy(c.lights, &steel, 12);
    memcpy(c.undersuit, under, 12); memcpy(c.skin, skin, 12); memcpy(c.visor, REACH_VISOR[0], 12);
    if (e.model_zoom) e.model_zoom(0.0f);
    if (e.model_headroom) e.model_headroom(0.0f);
    return e.render_model(path, picks, n, c, yaw, w, h);
}

// the tab's page: the 15 bots, how they suit up, the re-roll ---- the Advanced tab: Scaling difficulty.
// native\bin\scaling.ini, read by brain/scaling.py settings: lock=, rating= (percent, while locked), use= (0 Standard,
// k the k-th profile), then profile=<name>|<key>=<percent>|... A profile weights each hand setting against the rating.
// SP_KEY / SP_LABEL: brain/scaling.py PARAMS, in its order (tools/test_scaling.py holds them to it)
enum { SP_N = 15 };
static const char* SP_KEY[SP_N] = { "reaction", "aim", "aim_speed", "flick", "tracking", "decide", "overshoot", "turn",
                                    "head", "lead", "trigger", "ram", "memory", "hear", "dry" };
static const char* SP_LABEL[SP_N] = { "Reaction time", "Aim accuracy", "Aim speed", "Flick speed", "Tracking",
                                      "Decision speed", "Flick control", "Turn speed", "Headshots", "Leading shots",
                                      "Trigger discipline", "Ramming accuracy", "Memory", "Callout hearing",
                                      "Shots before moving on" };
struct scale_prof { char name[24]; int w[SP_N]; };
static scale_prof g_sp[8];
static int g_sp_n = 0, g_sp_use = 0, g_sp_rating = 100;
static uint32_t g_sp_lock = 0;
static bool g_sp_read = false, g_sp_confirm = false;
static ULONGLONG g_sp_asked = 0;                           // a change waits for its numbers (refreshed 300 ms after the last)
static void sp_load() {
    if (g_sp_read) return;
    g_sp_read = true;
    wchar_t p[260]; bin_file(p, 260, L"scaling.ini");
    FILE* f = nullptr;
    if (_wfopen_s(&f, p, L"r") != 0 || !f) return;
    char line[512];
    while (fgets(line, sizeof line, f)) {
        for (char* c = line; *c; c++) if (*c == '\r' || *c == '\n') *c = 0;
        unsigned v;
        if (sscanf_s(line, "lock=%u", &v) == 1) g_sp_lock = v != 0;
        else if (sscanf_s(line, "rating=%u", &v) == 1) g_sp_rating = v < 1 ? 1 : (int)v;
        else if (sscanf_s(line, "use=%u", &v) == 1) g_sp_use = (int)v;
        else if (!strncmp(line, "profile=", 8) && g_sp_n < 8) {
            scale_prof& sp = g_sp[g_sp_n++];
            for (int k = 0; k < SP_N; k++) sp.w[k] = 100;
            char* ctx = nullptr;
            char* tok = strtok_s(line + 8, "|", &ctx);
            strncpy_s(sp.name, tok ? tok : "Profile", _TRUNCATE);
            while ((tok = strtok_s(nullptr, "|", &ctx)) != nullptr) {
                char* eq = strchr(tok, '=');
                if (!eq) continue;
                *eq = 0;
                int k = key_index(tok, SP_KEY, SP_N, -1), w = atoi(eq + 1);
                if (k >= 0) sp.w[k] = w < 1 ? 1 : w;
            }
        }
    }
    fclose(f);
    if (g_sp_use > g_sp_n) g_sp_use = 0;
}
static void sp_save() {                                    // at once (the panel may close); the numbers a moment later
    wchar_t p[260]; bin_file(p, 260, L"scaling.ini");
    FILE* f = nullptr;
    if (_wfopen_s(&f, p, L"w") != 0 || !f) return;
    fprintf(f, "lock=%u\nrating=%d\nuse=%d\n", g_sp_lock, g_sp_rating, g_sp_use);
    for (int i = 0; i < g_sp_n; i++) {
        for (char* c = g_sp[i].name; *c; c++) if (*c == '|' || *c == '=') *c = '/';
        fprintf(f, "profile=%s", g_sp[i].name[0] ? g_sp[i].name : "Profile");
        for (int k = 0; k < SP_N; k++) fprintf(f, "|%s=%d", SP_KEY[k], g_sp[i].w[k]);
        fprintf(f, "\n");
    }
    fclose(f);
    g_sp_asked = GetTickCount64();
}
static int sp_step(int v) { return v < 100 ? 5 : v < 1000 ? 10 : 100; }   // (a rating from 1% to many thousands)

// ---- the Experimental tab (upstream 0.3.0, build 20261114-2230): switches for features still being tried, kept in
// native/bin/experimental.ini (key=value). (custom, Nov 24, owner) only Halo: Reach's third person, its first person
// passenger and its smaller reticle live here, every one off until the owner turns it on; his Vehicle Warfare,
// Unfair-Bots and Halo: CE body options are not taken (their keys in an older file are read past and not written).
// botcore reads the switches itself (reach.cpp, on the game thread), so the brain does not read this file
static bool g_exp_read;
static uint32_t g_exp_passenger_fp, g_exp_third_person, g_exp_tp_reticle = 1;
// third person's view: the shoulder (0 right, 1 left), the distance (0 near, 1 middle, 2 far), and the keys that switch
// them in play: virtual key codes, any keyboard key or mouse button the player presses for them in the panel; no
// controller button (the owner, Nov 24). 0: none
static int g_exp_shoulder, g_exp_distance = 1, g_exp_side_key = VK_XBUTTON1, g_exp_dist_key = VK_XBUTTON2;
static void vk_name(int vk, char* out, size_t cap) {          // a key's name as the keyboard prints it
    switch (vk) {
    case 0: strcpy_s(out, cap, "None"); return;
    case VK_LBUTTON: strcpy_s(out, cap, "Left mouse"); return;
    case VK_RBUTTON: strcpy_s(out, cap, "Right mouse"); return;
    case VK_MBUTTON: strcpy_s(out, cap, "Middle mouse"); return;
    case VK_XBUTTON1: strcpy_s(out, cap, "Mouse 4"); return;
    case VK_XBUTTON2: strcpy_s(out, cap, "Mouse 5"); return;
    }
    UINT sc = MapVirtualKeyA((UINT)vk, MAPVK_VK_TO_VSC);
    bool ext = vk == VK_LEFT || vk == VK_RIGHT || vk == VK_UP || vk == VK_DOWN || vk == VK_INSERT || vk == VK_DELETE ||
               vk == VK_HOME || vk == VK_END || vk == VK_PRIOR || vk == VK_NEXT || vk == VK_RCONTROL || vk == VK_RMENU;
    if (!sc || !GetKeyNameTextA((LONG)(sc << 16 | (ext ? 1 << 24 : 0)), out, (int)cap)) sprintf_s(out, cap, "Key %d", vk);
}
static void exp_load() {
    if (g_exp_read) return;
    g_exp_read = true;
    wchar_t p[260]; bin_file(p, 260, L"experimental.ini");
    FILE* f = nullptr;
    if (_wfopen_s(&f, p, L"r") != 0 || !f) return;
    char line[128];
    while (fgets(line, sizeof line, f)) {
        unsigned v;
        if (sscanf_s(line, "passenger_fp=%u", &v) == 1) g_exp_passenger_fp = v != 0;
        else if (sscanf_s(line, "third_person=%u", &v) == 1) g_exp_third_person = v != 0;
        else if (sscanf_s(line, "tp_reticle=%u", &v) == 1) g_exp_tp_reticle = v != 0;
        else if (sscanf_s(line, "shoulder=%u", &v) == 1) g_exp_shoulder = v ? 1 : 0;
        else if (sscanf_s(line, "distance=%u", &v) == 1) g_exp_distance = v < 3 ? (int)v : 1;
        else if (sscanf_s(line, "shoulder_vk=%u", &v) == 1) g_exp_side_key = v < 256 ? (int)v : 0;
        else if (sscanf_s(line, "distance_vk=%u", &v) == 1) g_exp_dist_key = v < 256 ? (int)v : 0;
    }
    fclose(f);
}
static void exp_save() {
    wchar_t p[260]; bin_file(p, 260, L"experimental.ini");
    FILE* f = nullptr;
    if (_wfopen_s(&f, p, L"w") != 0 || !f) return;
    fprintf(f, "passenger_fp=%u\nthird_person=%u\ntp_reticle=%u\nshoulder=%d\ndistance=%d\nshoulder_vk=%d\ndistance_vk=%d\n",
            (unsigned)g_exp_passenger_fp, (unsigned)g_exp_third_person, (unsigned)g_exp_tp_reticle, g_exp_shoulder,
            g_exp_distance, g_exp_side_key, g_exp_dist_key);
    fclose(f);
}
// (botcore, reach.cpp / third_person.cpp / passenger_fp.cpp: Halo: Reach only)
bool bots_panel_passenger_fp() { exp_load(); return g_exp_passenger_fp != 0; }
bool bots_panel_third_person() { exp_load(); return g_exp_third_person != 0; }
bool bots_panel_tp_reticle() { exp_load(); return g_exp_tp_reticle != 0; }
int bots_panel_shoulder() { exp_load(); return g_exp_shoulder ? -1 : 1; }
void bots_panel_flip_shoulder() { exp_load(); g_exp_shoulder ^= 1; exp_save(); }
int bots_panel_shoulder_key() { exp_load(); return g_exp_side_key; }
int bots_panel_distance() { exp_load(); return g_exp_distance; }
void bots_panel_cycle_distance() { exp_load(); g_exp_distance = (g_exp_distance + 1) % 3; exp_save(); }
int bots_panel_distance_key() { exp_load(); return g_exp_dist_key; }

static void experimental_settings(bots_panel_env& e, bool& changed, ImVec2 body0, float w, float h) {
    using namespace ui;
    (void)e; (void)changed;
    exp_load();
    ImDrawList* dl = ImGui::GetWindowDrawList();
    dl->AddRectFilled(body0, ImVec2(body0.x + w, body0.y + h), SURF);
    dl->AddRect(body0, ImVec2(body0.x + w, body0.y + h), LINE);
    // (a scrolling page: third person's controls go past the footer)
    ImGui::SetCursorScreenPos(ImVec2(body0.x + px(20), body0.y + px(16)));
    ImGui::BeginChild("##experimental", ImVec2(w - px(28), h - px(24)), ImGuiChildFlags_NavFlattened, ImGuiWindowFlags_NoBackground);   // (the pad moves in and out freely)
    ImGui::PushTextWrapPos(w - px(52));
    muted("Features still being tried, for Halo: Reach only. They may not play well yet. Every one is off until you "
          "turn it on.");
    // (upstream 0.3.0, build 20261116-2330) third person: reach.cpp hr_tp_apply and third_person.cpp
    ImGui::Dummy(ImVec2(0, px(18)));
    if (toggle("Third person", &g_exp_third_person)) exp_save();
    muted("Halo: Reach: play from over your Spartan's shoulder. A scope switches to first person until you lower it. "
          "Vehicles keep their own cameras. Not in Theater films.");
    if (g_exp_third_person) {
        static const char* const SIDES[2] = { "Right", "Left" };
        static const char* const DISTS[3] = { "Near", "Middle", "Far" };
        // a key: its button shows it; pressed, it waits for the next key or mouse button (Esc: none), any of them
        static int* waiting = nullptr;               // the key being set
        static ULONGLONG wait_from = 0;
        static bool held[256];                       // keys down when the wait began (a click that started it)
        struct row { const char* cap; const char* id; const char* const* labels; int n; int* v; float w; };
        row rows[4] = { { "SHOULDER", "tpside", SIDES, 2, &g_exp_shoulder, px(220) },
                        { "SHOULDER KEY", "tpsidekey", nullptr, 0, &g_exp_side_key, px(260) },
                        { "DISTANCE", "tpdist", DISTS, 3, &g_exp_distance, px(330) },
                        { "DISTANCE KEY", "tpdistkey", nullptr, 0, &g_exp_dist_key, px(260) } };
        for (const row& r : rows) {
            ImGui::Dummy(ImVec2(0, px(6)));
            push(SMALL);
            ImGui::TextColored(v4(TEXT2), "%s", r.cap);
            pop();
            if (r.labels) { if (segmented(r.id, r.labels, r.n, r.v, r.w)) exp_save(); continue; }
            char name[64], label[96];
            vk_name(*r.v, name, sizeof name);
            if (waiting == r.v) sprintf_s(label, "Press a key or mouse button...##%s", r.id);
            else sprintf_s(label, "%s##%s", name, r.id);
            if (button(label, waiting == r.v ? PRIMARY : SECONDARY, ImVec2(r.w, px(36))) && !waiting) {
                waiting = r.v;
                wait_from = GetTickCount64();
                for (int k = 1; k < 256; k++) held[k] = (GetAsyncKeyState(k) & 0x8000) != 0;
            }
        }
        if (waiting) {                               // the next key pressed (not one already down when it began)
            for (int k = 1; k < 256 && waiting; k++) {
                bool down = (GetAsyncKeyState(k) & 0x8000) != 0;
                if (!down) { held[k] = false; continue; }
                if (held[k] || GetTickCount64() - wait_from < 150) continue;
                *waiting = k == VK_ESCAPE ? 0 : k;
                waiting = nullptr;
                exp_save();
            }
            if (waiting && GetTickCount64() - wait_from > 8000) waiting = nullptr;   // (nothing pressed: as it was)
        }
        muted("In a match, the shoulder key moves the view to the other shoulder and the distance key steps it nearer or "
              "farther. Click a key's button, then press the keyboard key or mouse button you want (Esc: none). No "
              "controller button.");
        // (upstream 0.3.0, build 20261117-2300) the smaller reticle: reach.cpp hr_reticle, only while third person is on
        ImGui::Dummy(ImVec2(0, px(10)));
        if (toggle("Smaller reticle", &g_exp_tp_reticle)) exp_save();
        muted("Each weapon's reticle is drawn smaller in third person, on foot. Full size again with a scope up, in a "
              "vehicle or with third person off.");
    }
    // (upstream 0.3.0, build 20261115-0215) first person passenger: reach.cpp hr_passenger_fp and passenger_fp.cpp
    ImGui::Dummy(ImVec2(0, px(18)));
    if (toggle("First person passenger", &g_exp_passenger_fp)) exp_save();
    muted("Halo: Reach: riding as a passenger, you see from your own eyes, as in Halo: CE. Not on a gun or at the "
          "wheel. Off puts every seat back to the game's own third person view.");
    ImGui::Dummy(ImVec2(0, px(10)));
    ImGui::PopTextWrapPos();
    ImGui::EndChild();
}

static void advanced_settings(bots_panel_env& e, bool& changed, ImVec2 body0, float w, float h) {
    using namespace ui;
    sp_load();
    if (g_sp_asked && GetTickCount64() - g_sp_asked > 300) { g_sp_asked = 0; scale_refresh(); }
    int games = e.scale_games ? (int)*e.scale_games : 5;
    scale_view v = scale_read(games);
    ImDrawList* dl = ImGui::GetWindowDrawList();
    float gap = px(16), left_w = px(560), right_w = w - left_w - gap;
    // left: the rating, games averaged, the lock
    dl->AddRectFilled(body0, ImVec2(body0.x + left_w, body0.y + h), SURF);
    dl->AddRect(body0, ImVec2(body0.x + left_w, body0.y + h), LINE);
    ImGui::SetCursorScreenPos(ImVec2(body0.x + px(20), body0.y + px(16)));
    ImGui::BeginGroup();
    ImGui::PushTextWrapPos(body0.x + left_w - px(20) - ImGui::GetWindowPos().x);
    caption("Scaling difficulty: skill rating");
    push(TITLE);
    ImGui::TextUnformatted(v.skill);
    pop();
    if (g_sp_lock) {                                       // (the lock beside the number)
        ImGui::SameLine(0, px(12));
        ImGui::SetCursorPosY(ImGui::GetCursorPosY() + px(10));
        push(SMALL);
        ImGui::TextColored(v4(GOLD), "LOCKED");
        pop();
    }
    push(SMALL);
    scale_summary(v, games, false);
    pop();
    muted("100% is a skilled human player's baseline; Legendary's hands are about 150%. Game sense (memory, callouts) "
          "is Legendary's up to 150% and grows past it above. Turn speed tops out at 2000 degrees a second.");
    ImGui::Dummy(ImVec2(0, px(12)));
    scale_games_setting(e, changed);
    ImGui::Dummy(ImVec2(0, px(16)));
    if (toggle("Lock the rating", &g_sp_lock)) {
        if (g_sp_lock) g_sp_rating = atoi(v.skill) > 0 ? atoi(v.skill) : 100;   // (where it stands now)
        sp_save();
    }
    muted(g_sp_lock ? "The bots stay at this rating. Your games still count for when you unlock it."
                    : "Every game you finish on Scaling moves the rating.");
    if (g_sp_lock) {
        ImGui::Dummy(ImVec2(0, px(4)));
        caption("Locked rating");
        if (stepper("sprating", &g_sp_rating, 1, 100000, "%", sp_step(g_sp_rating))) sp_save();
    }
    ImGui::PopTextWrapPos();
    ImGui::EndGroup();
    // right: custom profiles, each hand setting's weight
    ImVec2 r0(body0.x + left_w + gap, body0.y);
    dl->AddRectFilled(r0, ImVec2(r0.x + right_w, r0.y + h), SURF);
    dl->AddRect(r0, ImVec2(r0.x + right_w, r0.y + h), LINE);
    ImGui::SetCursorScreenPos(ImVec2(r0.x + px(20), r0.y + px(16)));
    ImGui::BeginGroup();
    ImGui::PushTextWrapPos(r0.x + right_w - px(20) - ImGui::GetWindowPos().x);
    caption("Custom profiles");
    muted("Weight each setting against the rating: 150% plays it half as well again, 50% half as well.", false);
    ImGui::Dummy(ImVec2(0, px(6)));
    // the profiles as one row of choices: Standard, then his own
    for (int i = 0; i <= g_sp_n; i++) {
        if (i) ImGui::SameLine(0, px(6));
        bool on = g_sp_use == i;
        ImGui::PushID(i);
        ImGui::PushStyleColor(ImGuiCol_Button, on ? v4(alpha(ACCENT, 0.16f)) : v4(SURF2));
        ImGui::PushStyleColor(ImGuiCol_ButtonHovered, on ? v4(alpha(ACCENT, 0.24f)) : v4(HOVER));
        ImGui::PushStyleColor(ImGuiCol_ButtonActive, v4(alpha(ACCENT, 0.3f)));
        ImGui::PushStyleColor(ImGuiCol_Border, on ? v4(ACCENT) : v4(LINE));
        ImGui::PushStyleColor(ImGuiCol_Text, on ? v4(TEXT) : v4(TEXT2));
        ImGui::PushStyleVar(ImGuiStyleVar_FrameBorderSize, 1.0f);
        ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(px(12), px(7)));
        push(SMALL);
        if (ImGui::Button(i ? g_sp[i - 1].name : "Standard")) { g_sp_use = i; g_sp_confirm = false; sp_save(); }
        pop();
        ImGui::PopStyleVar(2);
        ImGui::PopStyleColor(5);
        ImGui::PopID();
    }
    ImGui::BeginDisabled(g_sp_n >= 8);
    ImGui::SameLine(0, px(12));
    if (button("+  New profile", GHOST, ImVec2(0, 0), true)) {
        scale_prof& sp = g_sp[g_sp_n++];
        sprintf_s(sp.name, "Profile %d", g_sp_n);
        for (int k = 0; k < SP_N; k++) sp.w[k] = g_sp_use ? g_sp[g_sp_use - 1].w[k] : 100;   // (a copy of the one in use)
        g_sp_use = g_sp_n;
        g_sp_confirm = false;
        sp_save();
    }
    ImGui::EndDisabled();
    ImGui::Dummy(ImVec2(0, px(6)));
    scale_prof* sp = g_sp_use ? &g_sp[g_sp_use - 1] : nullptr;
    if (sp) {                                              // its name, and Delete (a second press confirms)
        push(SMALL);
        ImGui::AlignTextToFramePadding();
        ImGui::TextColored(v4(TEXT2), "NAME");
        pop();
        ImGui::SameLine(0, px(12));
        ImGui::SetNextItemWidth(px(300));
        push(BODY);
        if (ImGui::InputText("##spname", sp->name, sizeof sp->name)) sp_save();
        pop();
        ImGui::SameLine(0, px(12));
        if (button(g_sp_confirm ? "Delete it?" : "Delete profile", DANGER_K, ImVec2(0, 0), true)) {
            if (!g_sp_confirm) g_sp_confirm = true;
            else {
                for (int i = g_sp_use - 1; i < g_sp_n - 1; i++) g_sp[i] = g_sp[i + 1];
                g_sp_n--;
                g_sp_use = 0;
                g_sp_confirm = false;
                sp_save();
                sp = nullptr;
            }
        }
    } else {
        muted("Standard: every setting plays at the rating. Make a profile to weight them.", false);
    }
    ImGui::Dummy(ImVec2(0, px(6)));
    // each setting: its weight, what it plays at, its value (the view's rows, brain/scaling.py)
    ImGui::BeginChild("sprows", ImVec2(right_w - px(40), r0.y + h - px(16) - ImGui::GetCursorScreenPos().y),
                      ImGuiChildFlags_NavFlattened);
    push(SMALL);
    ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(px(6), px(2)));   // (rows of 24 px: all 15 in view at 1080p)
    ImGui::PushStyleVar(ImGuiStyleVar_CellPadding, ImVec2(px(4), px(0)));
    if (ImGui::BeginTable("spt", 4, ImGuiTableFlags_SizingFixedFit | ImGuiTableFlags_PadOuterX)) {
        ImGui::TableSetupColumn("Setting", ImGuiTableColumnFlags_WidthFixed, px(200));
        ImGui::TableSetupColumn("Weight", ImGuiTableColumnFlags_WidthFixed, px(190));
        ImGui::TableSetupColumn("Plays at", ImGuiTableColumnFlags_WidthFixed, px(100));
        ImGui::TableSetupColumn("Value", ImGuiTableColumnFlags_WidthStretch);
        ImGui::TableNextRow();
        static const char* HEAD[4] = { "SETTING", "WEIGHT", "PLAYS AT", "VALUE" };
        for (int c = 0; c < 4; c++) { ImGui::TableNextColumn(); ImGui::TextColored(v4(TEXT2), "%s", HEAD[c]); }
        for (int k = 0; k < SP_N; k++) {
            ImGui::TableNextRow();
            ImGui::TableNextColumn();
            ImGui::AlignTextToFramePadding();
            ImGui::TextUnformatted(SP_LABEL[k]);
            ImGui::TableNextColumn();
            if (sp) {
                ImGui::PushID(k);
                if (stepper("w", &sp->w[k], 10, 1000, "%", 10, 22, 90)) sp_save();   // (compact: all 12 in view)
                ImGui::PopID();
            } else {
                ImGui::AlignTextToFramePadding();
                ImGui::TextColored(v4(TEXT2), "100%%");
            }
            bool row = k < v.n && !strcmp(v.label[k], SP_LABEL[k]);   // (the view's rows in the same order)
            ImGui::TableNextColumn();
            ImGui::AlignTextToFramePadding();
            ImGui::TextColored(v4(TEXT), "%s", row ? v.pct[k] : "-");
            ImGui::TableNextColumn();
            ImGui::AlignTextToFramePadding();
            ImGui::TextColored(v4(TEXT2), "%s", row ? v.val[k] : "-");
        }
        ImGui::EndTable();
    }
    ImGui::PopStyleVar(2);
    pop();
    ImGui::EndChild();
    ImGui::PopTextWrapPos();
    ImGui::EndGroup();
}

static void mod_settings(bots_panel_env& e, bool& changed, ImVec2 body0, float w, float h) {
    using namespace ui;
    ImDrawList* dl = ImGui::GetWindowDrawList();
    float gap = px(16), right_w = px(520), left_w = w - right_w - gap;
    // left: the bots
    dl->AddRectFilled(body0, ImVec2(body0.x + left_w, body0.y + h), SURF);
    dl->AddRect(body0, ImVec2(body0.x + left_w, body0.y + h), LINE);
    ImGui::SetCursorScreenPos(ImVec2(body0.x + px(20), body0.y + px(16)));
    ImGui::BeginGroup();
    // (custom, Nov 11) the bots in the lobby now, whoever they are (Bot Matchmaking's pool or the install's 15): each
    // opens the bot editor, its look, clan tag and name saved to that bot (profile_ensure); its difficulty and play
    // style shown under it (the Bots tab sets them)
    if (g_edit_pending[0]) {                                 // (the Bots tab inspector's "Edit look")
        int k = profile_ensure(g_edit_pending);
        g_edit_pending[0] = 0;
        if (k >= 0) open_editor(k);
    }
    const hb_roster& lr = *e.roster;
    caption("Bot profiles: in your lobby");
    muted("The bots in your next match. Each keeps its name, clan tag, look, difficulty and play style.", false);
    ImGui::Dummy(ImVec2(0, px(8)));
    int n = lr.n;
    float col_w = (left_w - px(40)) / 3.0f;
    ImVec2 g0 = ImGui::GetCursorScreenPos();
    push(BODY);
    int open_k = -1;
    for (int i = 0; i < n; i++) {                            // each bot opens the bot editor
        const hb_bot& lb = lr.bot[i];
        ImVec2 c(g0.x + (i % 3) * col_w, g0.y + (i / 3) * px(62));
        ImGui::SetCursorScreenPos(ImVec2(c.x - px(8), c.y - px(8)));
        ImGui::PushID(i);
        bool click = nav_button("prof", ImVec2(col_w - px(8), px(54)));
        bool hov = ImGui::IsItemHovered();
        ImGui::PopID();
        if (click) open_k = i;        // (opened after the loop: OpenPopup inside PushID(i) named another popup)
        if (hov) {
            dl->AddRectFilled(ImVec2(c.x - px(8), c.y - px(8)), ImVec2(c.x + col_w - px(16), c.y + px(46)), HOVER, px(3));
            ImGui::SetTooltip("Edit name, clan tag and armor");
        }
        dl->AddRectFilled(ImVec2(c.x - px(8), c.y - px(6)), ImVec2(c.x - px(5), c.y + px(44)), TEAM_COL[lb.team < HB_TEAMS_MAX ? lb.team : 0]);
        const char* clan = profile_clan_of(lb.name);
        float x = c.x;
        if (clan[0]) {
            char tagbuf[12]; sprintf_s(tagbuf, "[%s]", clan);
            dl->AddText(ImVec2(x, c.y), ACCENT, tagbuf);
            x += ImGui::CalcTextSize(tagbuf).x + px(8);
        }
        dl->AddText(ImVec2(x, c.y), TEXT, lb.name);
        char sub[48];
        sprintf_s(sub, "%s  -  %s", tier_name(lb.tier), STYLE_NAME[lb.style < HB_STYLES ?lb.style : HB_STYLE_ANY]);
        push(SMALL);
        dl->AddText(ImVec2(c.x, c.y + px(26)), TEXT2, sub);
        pop();
    }
    if (open_k >= 0) {
        int k = profile_ensure(lr.bot[open_k].name);
        if (k >= 0) open_editor(k);
    }
    ImGui::SetCursorScreenPos(ImVec2(g0.x, g0.y + ((n + 2) / 3) * px(62)));
    if (n) muted("Pick a bot to change its name, clan tag and armor. Difficulty and play style: the Bots tab.", false);
    if (n == 0) dl->AddText(g0, TEXT2, "No bots in your lobby yet: add some in the Bots tab.");
    pop();
    if (e.matchmaking) {                                     // Bot Matchmaking (custom, Nov 10): the pool and its queue
        ImGui::Dummy(ImVec2(0, px(18)));
        ImGui::PushTextWrapPos(body0.x + left_w - px(20) - ImGui::GetWindowPos().x);   // (window-local x)
        caption("Bot Matchmaking");
        uint32_t was = *e.matchmaking;
        if (toggle(*e.matchmaking ? "On" : "Off", e.matchmaking)) {
            changed = true;
            // switched on in the main lobby: the next bots take the seats now, so the list shows the pool at once
            if (!was && *e.matchmaking && !hb_panel_firefight) bot_pool_rotate(*e.roster, *e.difficulty);
        }
        if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip))
            ImGui::SetTooltip("On: after each match the next bots from your pool take the seats.\n"
                              "Off: the same bots every match, as you set them.");
        if (*e.matchmaking) {                                // (custom, Nov 16) the pool's 4v4 or 8v8 file
            ImGui::SameLine(0, px(12));
            static const char* FMT[2] = { "4v4", "8v8" };
            int fi = hb_pool_format >= 8 ? 1 : 0;
            if (segmented("pool_fmt", FMT, 2, &fi, px(130))) { bot_pool_set_format(fi ? 8u : 4u); changed = true; }
            if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip))
                ImGui::SetTooltip("Which pool file the queue reads: bot_pool_4v4.txt or bot_pool_8v8.txt, both made from\n"
                                  "bot_pool.txt. Clans join in parties of up to 4 (4v4) or 8 (8v8), spread out through\n"
                                  "the file; each file keeps its own place in the queue.");
        }
        char st[200];
        if (bot_pool_size())
            sprintf_s(st, "%d names in your pool, %d bots with saved settings. After each match the next %d take the seats.",
                      bot_pool_size(), bot_pool_saved_count(), e.roster->n < bot_pool_size() ? e.roster->n : bot_pool_size());
        else sprintf_s(st, "Your pool is empty: add names to native\\bin\\bot_pool.txt, one per line.");
        muted(st);
        if (bot_pool_size()) {
            char up[160] = "Next up: ";
            for (int k = 0; k < 5 && k < bot_pool_size(); k++) {
                if (k) strcat_s(up, ", ");
                strcat_s(up, bot_pool_upcoming(k));
            }
            if (bot_pool_size() > 5) strcat_s(up, ", ...");
            muted(up);
        }
        muted("Add names any time to native\\bin\\bot_pool.txt, one per line, in the order they should join. "
              "A bot you change in the Bots tab keeps its difficulty and play style when it comes back.");
        muted("Name*5 on one line brings that bot 5 times, spread through the queue. Bots with the same clan tag are a "
              "party: they usually join together, up to 4 in 4v4 or 8 in 8v8, and always play on one team, the one "
              "without you when they fit. Teams are even, then dealt by skill rating: each bot its own (Easy about 400, "
              "Normal 600, Heroic 800, Tactician 950, Legendary 1300, Mythic 1600, Demon 1650, Noble 1700), you 1600.");
        if (button("Reload pool", GHOST, ImVec2(0, 0), true) && g_pool_dir[0]) bot_pool_load(g_pool_dir);
        if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip)) ImGui::SetTooltip("Read bot_pool.txt again (it is also read after every match)");
        static char grouped_msg[120] = "";
        ImGui::SameLine();
        if (button("Reshuffle clans", GHOST, ImVec2(0, 0), true)) {   // (custom, Nov 16: was Group parties)
            int g = bot_pool_reshuffle();
            if (g < 0) strcpy_s(grouped_msg, "Couldn't write bot_pool_4v4.txt or bot_pool_8v8.txt. Check they aren't read-only or open elsewhere.");
            else if (g == 0) strcpy_s(grouped_msg, "No clan has two or more bots in your pool: nothing to spread.");
            else sprintf_s(grouped_msg, "%d %s spread out again in both files. bot_pool.txt is unchanged.", g, g == 1 ? "clan" : "clans");
        }
        if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip))
            ImGui::SetTooltip("Makes bot_pool_4v4.txt and bot_pool_8v8.txt again with the clans' parties in new places\n"
                              "(each clan apart, some beside another clan so they meet). bot_pool.txt is not changed.");
        if (grouped_msg[0]) muted(grouped_msg);
        ImGui::PopTextWrapPos();
    }
    ImGui::EndGroup();
    // right: how they dress, the re-roll
    ImVec2 r0(body0.x + left_w + gap, body0.y);
    dl->AddRectFilled(r0, ImVec2(r0.x + right_w, r0.y + h), SURF);
    dl->AddRect(r0, ImVec2(r0.x + right_w, r0.y + h), LINE);
    ImGui::SetCursorScreenPos(ImVec2(r0.x + px(20), r0.y + px(16)));
    ImGui::BeginGroup();
    ImGui::PushTextWrapPos(r0.x + right_w - px(20) - ImGui::GetWindowPos().x);   // (window-local x)
    caption("How they suit up");
    push(BODY);
    ImGui::Text("%s", profiles_experience() ? "Modern Experience" : "Original Experience");
    pop();
    muted(profiles_experience() ? "Bot profiles can spawn with all armor customizations in MCC."
                                : "Bot profiles only spawn with original content from each game.");
    ImGui::Dummy(ImVec2(0, px(4)));
    push(BODY);
    ImGui::Text("Armor effects: %s", FX_NAME[profiles_effects()]);
    if (profiles_species() != 1) ImGui::Text("Species: %s", profiles_species() == 0 ? "Spartans only" : "Elites only");
    else if (profiles_elite_share() >= 0) ImGui::Text("Species: mixed, %d%% Elites", profiles_elite_share());
    else ImGui::TextUnformatted("Species: mixed");
    pop();
    ImGui::Dummy(ImVec2(0, px(10)));
    if (button("Re-roll profiles...", PRIMARY, ImVec2(px(240), px(46)))) {
        rr_experience = profiles_experience();
        rr_effects = profiles_effects();
        rr_species = profiles_species();
        rr_elite_share = profiles_elite_share() >= 0 ? profiles_elite_share() : 20;
        ImGui::OpenPopup("Re-roll bot profiles");
    }
    if (e.sounds) {                                          // the panel's sounds: their volume, 0 off
        ImGui::Dummy(ImVec2(0, px(18)));
        caption("Panel sounds");
        int v = (int)*e.sounds;
        ImGui::PushStyleColor(ImGuiCol_FrameBg, v4(SURF2));
        ImGui::PushStyleColor(ImGuiCol_FrameBgHovered, v4(HOVER));
        ImGui::PushStyleColor(ImGuiCol_FrameBgActive, v4(HOVER));
        ImGui::PushStyleColor(ImGuiCol_SliderGrab, v4(ACCENT));
        ImGui::PushStyleColor(ImGuiCol_SliderGrabActive, v4(ACCENT));
        ImGui::SetNextItemWidth(px(240));
        if (ImGui::SliderInt("##sounds", &v, 0, 100, v ? "%d%%" : "Off")) { *e.sounds = (uint32_t)v; changed = true; }
        if (ImGui::IsItemDeactivatedAfterEdit() && e.play_sound && v) e.play_sound(PS_SELECT, (uint32_t)v);   // (how loud)
        ImGui::PopStyleColor(5);
    }
    ImGui::PopTextWrapPos();
    ImGui::EndGroup();
    reroll_dialog(e, changed);
    bot_editor(e, changed);
}

static void confirm_clear(bots_panel_env& e, bool& changed) {
    using namespace ui;
    ImGui::SetNextWindowSize(ImVec2(px(480), 0));
    if (!ImGui::BeginPopupModal("Remove all bots", nullptr, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove))
        return;
    float W = ImGui::GetContentRegionAvail().x;
    push(TITLE);
    ImGui::TextUnformatted("Remove all bots?");
    pop();
    char t[96]; sprintf_s(t, "All %d bots leave the list. Quick setup makes a new one.", e.roster->n);
    muted(t);
    ImGui::Dummy(ImVec2(0, px(16)));
    float bw = px(150);
    ImGui::SetCursorPosX(ImGui::GetCursorPosX() + W - 2 * bw - px(10));
    if (button("Keep them", SECONDARY, ImVec2(bw, px(44))) || esc_pressed()) ImGui::CloseCurrentPopup();
    ImGui::SameLine(0, px(10));
    if (button("Remove all", DANGER_K, ImVec2(bw, px(44)))) {
        e.roster->n = 0; g_sel = -1; changed = true; ImGui::CloseCurrentPopup();
    }
    ImGui::EndPopup();
}

// the panel's sounds as WAV files in memory (overlay.cpp plays them, panel_preview --wavs writes them for
// tools/test_panel_sounds.py): made here, no sound files: 16-bit mono 22.05 kHz; the bytes written, 0 when kind or cap
// is wrong. In the style of Halo's own menus: short, low, muffled digital clicks and thunks, a falling pitch and a little
// filtered noise on the attack (Nov 14: the clean sine chimes before, up and down a step, sounded more like a fantasy
// RPG than Halo) (upstream 0.3.0, build 20261114-1630)
int panel_sound_wav(int kind, uint32_t volume, char* out, int cap) {
    if (kind < PS_MOVE || kind > PS_ERROR || cap < 44 + 2) return 0;
    // seconds, from Hz, to Hz (an exponential glide), tone loudness, noise loudness, noise low-pass (0..1, higher
    // brighter), decay (higher shorter), square-ness of the tone (0 sine .. 1 buzz)
    struct part { float s, f0, f1, a, nz, lp, dk, sq; };
    static const part P[5][2] = {
        { { 0.020f, 640, 520, 0.11f, 0.06f, 0.35f, 7.0f, 0.15f }, {} },                       // move: a soft tick
        { { 0.060f, 360, 210, 0.22f, 0.10f, 0.30f, 5.0f, 0.25f }, {} },                       // select: a thunk
        { { 0.064f, 300, 160, 0.20f, 0.08f, 0.22f, 5.0f, 0.20f }, {} },                       // back: a lower thunk
        { { 0.180f, 90, 180, 0.16f, 0.12f, 0.10f, 0.0f, 0.10f }, {} },                        // open: a low swell
        { { 0.075f, 150, 140, 0.18f, 0.03f, 0.25f, 1.5f, 0.85f },
          { 0.085f, 150, 135, 0.18f, 0.03f, 0.25f, 1.5f, 0.85f } } };                         // error: a buzz, twice
    const int rate = 22050, most = (cap - 44) / 2;
    short* pcm = (short*)(out + 44);
    int n = 0;
    uint32_t seed = 0x1234567u;
    for (const part& p : P[kind]) {
        if (p.s <= 0) continue;
        int m = (int)(p.s * rate);
        float ph = 0, lp = 0, g = p.f1 / p.f0;
        for (int i = 0; i < m && n < most; i++, n++) {
            float t = i / (float)rate, u = t / p.s;
            float env = kind == PS_OPEN ? sinf(3.14159f * u) * sinf(3.14159f * u)       // swells in and out
                      : expf(-p.dk * u) * (1.0f - expf(-t * 2500.0f)) * (1.0f - u * u);   // hit, fall, end clean
            ph += 6.28318f * p.f0 * powf(g, u) / rate;
            float s = sinf(ph), w = (1.0f - p.sq) * s + p.sq * (s > 0 ? 0.6f : -0.6f);
            seed = seed * 1664525u + 1013904223u;                                         // noise, low-passed
            lp += p.lp * (((seed >> 9) / 4194304.0f - 1.0f) - lp);
            float nz = p.nz * lp * (kind == PS_OPEN ? 1.0f : expf(-t * 160.0f) * 3.0f);   // (a click on the attack)
            pcm[n] = (short)(32767.0f * (volume / 100.0f) * env * (p.a * w + nz));
        }
    }
    char* h = out;
    auto put = [h](int at, uint32_t v, int bytes) { memcpy(h + at, &v, bytes); };
    memcpy(h, "RIFF", 4); put(4, 36 + n * 2, 4); memcpy(h + 8, "WAVEfmt ", 8); put(16, 16, 4); put(20, 1, 2);
    put(22, 1, 2); put(24, rate, 4); put(28, rate * 2, 4); put(32, 2, 2); put(34, 16, 2);
    memcpy(h + 36, "data", 4); put(40, n * 2, 4);
    return 44 + n * 2;
}

// ------------------------------------------------------------------ the panel's sounds All of them here, once a frame,
// from ImGui's own state: the keyboard's or the pad's focus moving to another control, a control pressed (a click,
// Enter / Space, the pad's A), back (Esc, the pad's B), the panel opening, a save that failed. The mouse moving over
// things makes none. A click counts when it lets go of the control it pressed (not a drag: turning the 3D view, a
// slider). The focus moving wins over Tab's press of a text box; the tick of it coming back as a list or dialog closes
// is left out. e.play_sound plays it (botcore: at the panel's volume, Settings)

static ImGuiID g_snd_nav = 0;
static bool g_snd_failed = false;
static void panel_sounds(bots_panel_env& e) {
    ImGuiContext& g = *ImGui::GetCurrentContext();
    int f = ImGui::GetFrameCount(), kind = -1;
    bool failed = g_edit_failed || rr_failed;
    bool click = ImGui::IsMouseReleased(0) && g.ActiveIdPreviousFrame != 0 && g.IO.MouseDragMaxDistanceSqr[0] < 36.0f;
    if (f - g_snd_frame > 1) kind = PS_OPEN;                 // (not drawn the frame before: it opened)
    else if (failed && !g_snd_failed) kind = PS_ERROR;
    else if (ImGui::IsKeyPressed(ImGuiKey_Escape, false) || ImGui::IsKeyPressed(ImGuiKey_GamepadFaceRight, false)) kind = PS_BACK;
    else if (g.NavCursorVisible && g.NavId != g_snd_nav && g_snd_nav != 0 && f > g_snd_quiet) kind = PS_MOVE;
    else if ((g.NavActivatePressedId != 0 && g.NavId == g_snd_nav) || click) kind = PS_SELECT;
    if (kind == PS_SELECT || kind == PS_BACK) g_snd_quiet = f + 3;
    g_snd_frame = f, g_snd_nav = g.NavId, g_snd_failed = failed;
    if (kind >= 0 && e.play_sound && e.sounds && *e.sounds) e.play_sound(kind, *e.sounds);
}

bool bots_panel(bots_panel_env& e) {
    using namespace ui;
    s = e.scale; font = e.f_body;
    if (ImGui::GetFrameCount() - g_snd_frame > 1) scale_refresh();   // (it opened: the last game's K/D counted)
    panel_sounds(e);
    g_make_texture = e.make_texture;
    g_env = &e;
    hb_roster& r = *e.roster;
    if (hb_panel_firefight)                                  // (upstream 0.3.0, 20261114-0323) the lobby's title decides
        hb_panel_firefight = e.title == 8 ? 1 : 2;           // the Firefight: ODST's (3 bots), else Reach's (7)
    if (hb_panel_firefight && r.n > roster_cap()) r.n = roster_cap();
    if (hb_panel_firefight) { r.teams = 1; for (int i = 0; i < r.n; i++) r.bot[i].team = 0; }   // (Firefight: yours)
    else if (r.teams < 2) r.teams = 2;
    if (r.teams > HB_TEAMS_MAX) r.teams = HB_TEAMS_MAX;
    for (int i = 0; i < r.n; i++)
        if (r.bot[i].team + 1 > r.teams) r.teams = r.bot[i].team + 1;
    bool changed = false;
    // (custom, Nov 14, owner: "bots that dont drive passenger vehicles cannot get wheelman") a Demon set to Wheelman,
    // by any path (its difficulty changed, the "for everyone" bar, a Mixed deal): Any style
    for (int i = 0; i < r.n; i++)
        if (!hb_style_fits(r.bot[i].tier, r.bot[i].style)) { r.bot[i].style = HB_STYLE_ANY; changed = true; }
    ImGuiIO& io = ImGui::GetIO();
    float W = io.DisplaySize.x * 0.94f < px(1400) ? io.DisplaySize.x * 0.94f : px(1400);
    float H = io.DisplaySize.y * 0.9f < px(860) ? io.DisplaySize.y * 0.9f : px(860);
    ImGui::SetNextWindowSize(ImVec2(W, H));
    ImGui::SetNextWindowPos(ImVec2(io.DisplaySize.x * 0.5f, io.DisplaySize.y * 0.5f), 0, ImVec2(0.5f, 0.5f));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(px(28), px(22)));
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(px(8), px(8)));
    ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(px(14), px(9)));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowBorderSize, 1.0f);
    ImGui::PushStyleVar(ImGuiStyleVar_FrameRounding, px(2));
    ImGui::PushStyleVar(ImGuiStyleVar_PopupRounding, px(2));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowRounding, 0.0f);
    ImGui::PushStyleColor(ImGuiCol_WindowBg, v4(BG));
    ImGui::PushStyleColor(ImGuiCol_PopupBg, v4(IM_COL32(10, 21, 32, 252)));
    ImGui::PushStyleColor(ImGuiCol_Border, v4(LINE));
    ImGui::PushStyleColor(ImGuiCol_Text, v4(TEXT));
    ImGui::PushStyleColor(ImGuiCol_DragDropTarget, v4(GOLD));
    ImGui::PushStyleColor(ImGuiCol_NavCursor, v4(FOCUS));
    ImGui::PushStyleColor(ImGuiCol_ModalWindowDimBg, ImVec4(0.0f, 0.02f, 0.04f, 0.6f));
    ImGui::PushStyleColor(ImGuiCol_ScrollbarBg, ImVec4(0, 0, 0, 0));
    ImGui::PushStyleColor(ImGuiCol_ScrollbarGrab, v4(LINE));
    ImGui::Begin("##bots_panel", e.open, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove |
                 ImGuiWindowFlags_NoCollapse | ImGuiWindowFlags_NoScrollbar | ImGuiWindowFlags_NoSavedSettings);
    ImDrawList* dl = ImGui::GetWindowDrawList();
    ImVec2 wp = ImGui::GetWindowPos();
    dl->AddRectFilled(wp, ImVec2(wp.x + W, wp.y + px(3)), ACCENT);                     // MCC's blue top edge
    float inner = ImGui::GetContentRegionAvail().x;

    // ---- header: title, game, on/off, close
    ImVec2 h0 = ImGui::GetCursorPos();
    push(TITLE);
    ImGui::TextUnformatted("BOTS");
    pop();
    ImGui::SameLine(0, px(16));
    ImGui::SetCursorPosY(h0.y + px(12));
    char sub[64]; sprintf_s(sub, "%s%s%s", e.title > 0 && e.title < 9 ? TITLE_NAME[e.title] : "",
                            e.title > 0 && e.title < 9 && TITLE_NAME[e.title][0] ? "  /  " : "",
                            hb_panel_firefight ? "FIREFIGHT" : "CUSTOM GAME");
    caption(sub);
    float tw = px(46) + px(12);
    push(BODY);
    tw += ImGui::CalcTextSize("Bots Off").x;
    pop();
    ImGui::SetCursorPos(ImVec2(h0.x + inner - tw - px(60), h0.y + px(6)));
    if (toggle(*e.enabled ? "Bots On" : "Bots Off", e.enabled)) changed = true;
    ImGui::SetCursorPos(ImVec2(h0.x + inner - px(40), h0.y + px(2)));
    if (icon_x("close", px(40), e.pad ? "Close (B)" : "Close (Esc)")) *e.open = false;
    ImGui::SetCursorPos(ImVec2(h0.x, h0.y + px(54)));
    line(10);

    // ---- tabs: the bots list | the mod's settings
    if (!ImGui::IsPopupOpen("", ImGuiPopupFlags_AnyPopupId | ImGuiPopupFlags_AnyPopupLevel)) {   // the pad's shoulders: the
        if (ImGui::IsKeyPressed(ImGuiKey_GamepadL1, false)) g_tab = g_tab > 0 ? g_tab - 1 : 0;   // tabs
        if (ImGui::IsKeyPressed(ImGuiKey_GamepadR1, false)) g_tab = g_tab < 3 ? g_tab + 1 : 3;   // (3: upstream 0.3.0, Experimental)
    }
    if (g_goto_settings) { g_tab = 1; g_goto_settings = false; }   // (the inspector's "Edit look")
    if (tab("Bots", g_tab == 0)) g_tab = 0;
    ImGui::SameLine(0, px(6));
    if (tab("Settings", g_tab == 1)) g_tab = 1;
    ImGui::SameLine(0, px(6));
    if (tab("Advanced", g_tab == 2)) g_tab = 2;
    ImGui::SameLine(0, px(6));
    if (tab("Experimental", g_tab == 3)) g_tab = 3;           // (upstream 0.3.0, build 20261114-2230)
    ImGui::Dummy(ImVec2(0, px(6)));
    if (g_tab >= 1) {
        float foot1 = px(78);
        if (g_open_popup) { ImGui::OpenPopup(g_open_popup); g_open_popup = nullptr; }   // (native/panel_preview.cpp)
        ImVec2 b0 = ImGui::GetCursorScreenPos();
        if (g_tab == 1) mod_settings(e, changed, b0, inner, wp.y + H - px(22) - foot1 - b0.y);
        else if (g_tab == 2) advanced_settings(e, changed, b0, inner, wp.y + H - px(22) - foot1 - b0.y);
        else experimental_settings(e, changed, b0, inner, wp.y + H - px(22) - foot1 - b0.y);
        ImGui::SetCursorScreenPos(ImVec2(wp.x + W - px(28) - px(170), wp.y + H - px(22) - foot1 + px(24)));
        if (button("Done", PRIMARY, ImVec2(px(170), px(46)))) *e.open = false;
        ImGui::End();
        ImGui::PopStyleColor(9);
        ImGui::PopStyleVar(7);
        return changed;
    }

    // ---- toolbar: what you have, roster actions, LiDAR
    {
        int teams_used = 0;
        for (int t = 0; t < r.teams; t++) teams_used += roster_on_team(r, t) > 0;
        char sum[80];
        sprintf_s(sum, r.n ? "%d %s on %d %s" : "No bots yet", r.n, r.n == 1 ? "bot" : "bots", teams_used, teams_used == 1 ? "team" : "teams");
        push(BODY);
        ImGui::AlignTextToFramePadding();
        ImGui::TextUnformatted(sum);
        pop();
        ImGui::SameLine(0, px(18));
        bool off = !*e.enabled || *e.lidar_mode;
        ImGui::BeginDisabled(*e.lidar_mode != 0);
        if (button("Quick setup", OUTLINE, ImVec2(0, 0), true)) {   // (the empty state has the one primary)
            qs_teams = r.teams < roster_max_teams(e.title) ? r.teams : roster_max_teams(e.title);
            int most = 0;
            for (int t = 0; t < r.teams; t++) most = roster_on_team(r, t) > most ? roster_on_team(r, t) : most;
            qs_per = most ? most : 4;
            qs_tier = (int)(*e.difficulty <= 11 ? *e.difficulty : 4);
            ImGui::OpenPopup("Quick setup");
        }
        ImGui::SameLine(0, px(14));
        if (!hb_panel_firefight) {                          // (Firefight: one team, nothing to balance)
            ImGui::BeginDisabled(r.n < 2);
            if (button("Balance teams", GHOST, ImVec2(0, 0), true)) { roster_balance(r); changed = true; }
            if (ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled | ImGuiHoveredFlags_ForTooltip)) ImGui::SetTooltip("Even teams counting you, each clan whole on one team (the one without you when it fits),\n"
                                                                                                                "then the teams' skill ratings (like Bot Matchmaking)");
            ImGui::SameLine(0, px(2));
            if (button("Shuffle teams", GHOST, ImVec2(0, 0), true)) { roster_shuffle(r, seed()); changed = true; }
            if (ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled | ImGuiHoveredFlags_ForTooltip)) ImGui::SetTooltip("New teams for everyone, same team sizes");
            ImGui::EndDisabled();
            ImGui::SameLine(0, px(2));
        }
        ImGui::BeginDisabled(r.n < 1);
        if (button("Remove all", DANGER_K, ImVec2(0, 0), true)) ImGui::OpenPopup("Remove all bots");
        ImGui::EndDisabled();
        ImGui::EndDisabled();
        // the data collector and LiDAR, right-aligned
        push(BODY);
        float lw = px(46) + px(12) + ImGui::CalcTextSize("LiDAR mapping").x;
        // (not in LiDAR mode: no fight to record there, and the players stepper needs the room)
        bool collect = e.collector && !*e.lidar_mode;
        float dw = collect ? px(46) + px(12) + ImGui::CalcTextSize("Data collector").x + px(36) : 0.0f;
        pop();
        ImGui::SameLine(inner - lw - dw + px(28) - (*e.lidar_mode ? px(260) : 0));
        if (collect) {                                      // records you for the Observer (tools/collector.py)
            ImGui::BeginDisabled(!*e.enabled);
            if (toggle("Data collector", e.collector)) changed = true;
            if (ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled | ImGuiHoveredFlags_ForTooltip))
                ImGui::SetTooltip("%s", !*e.enabled ? "Needs bots in the match: the bots' brain does the recording."
                                  : "Records you every match from the game itself: movement, aim, shots,\n"
                                    "guns and equipment (never your keyboard or controller). The Observer\n"
                                    "shows your positioning, reaction time, pace and accuracy. Saved on this\n"
                                    "PC in logs\\collect_*.jsonl.");
            ImGui::EndDisabled();
            ImGui::SameLine(0, px(36));
        }
        if (toggle("LiDAR mapping", e.lidar_mode)) changed = true;
        if (ImGui::IsItemHovered()) ImGui::SetTooltip("Mapping bots instead of fighters: they walk every floor and learn your jumps");
        if (*e.lidar_mode) {
            ImGui::SameLine(0, px(14));
            int lp = (int)*e.lidar_players;
            if (stepper("lidar", &lp, 2, 16, "players")) { *e.lidar_players = (uint32_t)lp; changed = true; }
        }
        (void)off;
    }
    ImGui::Dummy(ImVec2(0, px(6)));

    // ---- body: team cards | inspector
    float foot = px(78), insp_w = px(420), gap = px(16);
    ImVec2 body0 = ImGui::GetCursorScreenPos();
    float body_h = wp.y + H - px(22) - foot - body0.y;
    float grid_w = inner - insp_w - gap;
    // state banners over the grid
    const char* banner = nullptr;
    char btxt[160];
    if (*e.lidar_mode) {
        sprintf_s(btxt, "LiDAR mapping is on: %u mapping bots join your team instead of this list.", *e.lidar_players);
        banner = btxt;
    } else if (!*e.enabled) banner = "Bots are off: nobody on this list joins. Switch Bots on at the top.";
    else if (e.title == 1 && r.teams > 2) banner = "Halo: CE has two teams: bots on Green and later teams play as Red or Blue.";
    else if (!hb_panel_firefight && roster_balance_note()[0]) banner = roster_balance_note();   // (Nov 16: a clan split)
    else if (e.matchmaking && *e.matchmaking && !hb_panel_firefight && bot_pool_size() && r.n) {
        sprintf_s(btxt, "Bot Matchmaking is on (%s): after this match the next %d of your %d pool bots take these seats.",
                  hb_pool_format >= 8 ? "8v8" : "4v4", r.n < bot_pool_size() ? r.n : bot_pool_size(), bot_pool_size());
        banner = btxt;
    }
    else if (e.collector && *e.collector)                   // (not in LiDAR mode: that banner comes first)
        banner = "Data collector is on: your movement, aim, shots and guns are recorded each match (never your keys).";
    if (banner) {
        ImVec2 a = body0, b(body0.x + grid_w, body0.y + px(40));
        dl->AddRectFilled(a, b, alpha(GOLD, 0.12f));
        dl->AddRectFilled(a, ImVec2(a.x + px(3), b.y), GOLD);
        push(SMALL);
        dl->AddText(ImVec2(a.x + px(14), a.y + (px(40) - ImGui::GetFontSize()) * 0.5f), IM_COL32(255, 222, 150, 255), banner);
        pop();
        body0.y += px(48); body_h -= px(48);
    }
    ImGui::SetCursorScreenPos(body0);
    bool dim = *e.lidar_mode || !*e.enabled;
    if (dim) ImGui::PushStyleVar(ImGuiStyleVar_Alpha, 0.55f);
    if (r.n == 0 && !*e.lidar_mode) {
        // empty: one clear next step
        dl->AddRect(body0, ImVec2(body0.x + grid_w, body0.y + body_h), LINE);
        push(TITLE);
        const char* t1 = "No bots yet";
        ImVec2 ts = ImGui::CalcTextSize(t1);
        dl->AddText(ImVec2(body0.x + (grid_w - ts.x) * 0.5f, body0.y + body_h * 0.36f), TEXT, t1);
        pop();
        push(BODY);
        char ff2[96];
        sprintf_s(ff2, "Choose up to %d bots for your team, and how hard they play.", ff_bots());
        const char* t2 = hb_panel_firefight ? ff2 : "Choose how many teams and bots, and how hard they play.";
        ImVec2 t2s = ImGui::CalcTextSize(t2);
        dl->AddText(ImVec2(body0.x + (grid_w - t2s.x) * 0.5f, body0.y + body_h * 0.36f + px(48)), TEXT2, t2);
        pop();
        ImGui::SetCursorScreenPos(ImVec2(body0.x + (grid_w - px(220)) * 0.5f, body0.y + body_h * 0.36f + px(92)));
        if (button("Quick setup##empty", PRIMARY, ImVec2(px(220), px(46)))) {
            qs_teams = hb_panel_firefight ? 1 : 2; qs_per = hb_panel_firefight ? 3 : 4;
            qs_tier = (int)(*e.difficulty <= 11 ? *e.difficulty : 4);
            ImGui::OpenPopup("Quick setup");
        }
    } else {
        int maxt = roster_max_teams(e.title) > r.teams ? roster_max_teams(e.title) : r.teams;
        int cards = r.teams + (r.teams < maxt && r.teams < HB_TEAMS_MAX ? 1 : 0);
        int cols = cards < 4 ? cards : 4, rows = (cards + cols - 1) / cols;
        float cw = (grid_w - (cols - 1) * gap) / cols, ch = (body_h - (rows - 1) * gap) / rows;
        for (int c = 0; c < cards; c++) {
            ImGui::SetCursorScreenPos(ImVec2(body0.x + (c % cols) * (cw + gap), body0.y + (c / cols) * (ch + gap)));
            if (c < r.teams) team_card(e, c, ImVec2(cw, ch), changed);
            else add_team_card(e, ImVec2(cw, ch), changed);
        }
    }
    if (dim) ImGui::PopStyleVar();
    // inspector
    ImVec2 ip(body0.x + grid_w + gap, body0.y - (banner ? px(48) : 0));
    float ih = body_h + (banner ? px(48) : 0);
    dl->AddRectFilled(ip, ImVec2(ip.x + insp_w, ip.y + ih), SURF);
    dl->AddRect(ip, ImVec2(ip.x + insp_w, ip.y + ih), LINE);
    ImGui::SetCursorScreenPos(ImVec2(ip.x + px(18), ip.y + px(16)));
    ImGui::PushStyleColor(ImGuiCol_ChildBg, ImVec4(0, 0, 0, 0));
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(px(8), px(6)));
    ImGui::BeginChild("inspector", ImVec2(insp_w - px(36), ih - px(32)), ImGuiChildFlags_NavFlattened);   // (Tab goes on into it)
    inspector(e, changed);
    ImGui::EndChild();
    ImGui::PopStyleVar();
    ImGui::PopStyleColor();

    // ---- footer: difficulty for everyone, limits, Done
    ImGui::SetCursorScreenPos(ImVec2(wp.x + px(28), wp.y + H - px(22) - foot + px(14)));
    line(8);
    ImVec2 f0 = ImGui::GetCursorScreenPos();
    float rowh = px(46);                                    // everything centred on the Done button's row
    ImGui::SetCursorScreenPos(ImVec2(f0.x, f0.y + (rowh - px(18)) * 0.5f));
    caption("Difficulty");
    static const char* DN[DIFF_CHOICES] = { "Easy", "Normal", "Heroic", "Tactician", "Legendary", "Blind", "Mythic", "Demon",
                                            "Noble", "Experimental", "Mixed", "Scaling" };   // (DIFF_SHOWN)
    static const ImU32 DC[DIFF_CHOICES] = { TIER_COL[0], TIER_COL[1], TIER_COL[2], TACT_COL, TIER_COL[3], BLIND_COL,
                                            MYTHIC_COL, DEMON_COL, NOBLE_COL, EXPER_COL, ACCENT, SCALE_COL };
    int d = difficulty_slot(*e.difficulty <= 11 ? *e.difficulty : 4);
    ImGui::SetCursorScreenPos(ImVec2(f0.x + px(140), f0.y + (rowh - px(36)) * 0.5f));
    ImGui::BeginDisabled(r.n == 0 || *e.lidar_mode);
    if (segmented("all", DN, DIFF_CHOICES, &d, px(800), DC)) {   // (Mythic: 600 -> 660, Noble: 720, Experimental: 800)
        *e.difficulty = DIFF_SHOWN[d];
        for (int i = 0; i < r.n; i++) r.bot[i].tier = (uint8_t)roster_difficulty_tier(*e.difficulty, i);   // (both teams)
        changed = true;
    }
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_ForTooltip | ImGuiHoveredFlags_AllowWhenDisabled))
        scale_tooltip(e.scale_games ? (int)*e.scale_games : 5);
    ImGui::EndDisabled();
    char lim[96];
    if (hb_panel_firefight) sprintf_s(lim, "%d of %d bots. Firefight holds %d players.", r.n, ff_bots(), ff_bots() + 1);
    else sprintf_s(lim, "%d of %d bots. The game holds 16 players.", r.n, HB_ROSTER_MAX);
    push(SMALL);
    float lw2 = ImGui::CalcTextSize(lim).x;
    pop();
    ImGui::SetCursorScreenPos(ImVec2(wp.x + W - px(28) - px(170) - px(20) - lw2, f0.y + (rowh - px(18)) * 0.5f));
    muted(lim, false);
    ImGui::SetCursorScreenPos(ImVec2(wp.x + W - px(28) - px(170), f0.y));
    if (button("Done", PRIMARY, ImVec2(px(170), rowh))) *e.open = false;

    // ---- keys for the selected bot (not while typing a name)
    if (g_sel >= 0 && g_sel < r.n && !io.WantTextInput && ImGui::IsWindowFocused(ImGuiFocusedFlags_RootAndChildWindows)
        && !ImGui::IsPopupOpen("", ImGuiPopupFlags_AnyPopupId)) {
        int maxt = roster_max_teams(e.title);
        if (ImGui::IsKeyPressed(ImGuiKey_Delete)) { roster_remove(r, g_sel); g_sel = -1; changed = true; }
        else if (io.KeyCtrl && ImGui::IsKeyPressed(ImGuiKey_D) && r.n < roster_cap()) {
            hb_bot b = r.bot[g_sel]; roster_add(r, b.team, b.tier, b.style, seed()); g_sel = r.n - 1; changed = true;
        } else if (io.KeyCtrl && ImGui::IsKeyPressed(ImGuiKey_RightArrow)) {
            move_bot(r, g_sel, (r.bot[g_sel].team + 1) % maxt); changed = true;
        } else if (io.KeyCtrl && ImGui::IsKeyPressed(ImGuiKey_LeftArrow)) {
            move_bot(r, g_sel, (r.bot[g_sel].team + maxt - 1) % maxt); changed = true;
        } else if (ImGui::IsKeyPressed(ImGuiKey_DownArrow) && g_sel + 1 < r.n) g_sel++;
        else if (ImGui::IsKeyPressed(ImGuiKey_UpArrow) && g_sel > 0) g_sel--;
    }
    // the confirmations, once a frame at window level (opened by the toolbar or the empty state)
    if (g_open_popup) { ImGui::OpenPopup(g_open_popup); g_open_popup = nullptr; }
    quick_setup(e, changed);
    confirm_clear(e, changed);
    // (upstream 0.3.0, build 20261116-2330) a controller (or the arrows) past an edge comes round to the other side, up
    // and down and across; the regions inside are flattened into this window
    ImGui::NavMoveRequestTryWrapping(ImGui::GetCurrentWindow(), ImGuiNavMoveFlags_LoopY | ImGuiNavMoveFlags_LoopX);
    ImGui::End();
    ImGui::PopStyleColor(9);
    ImGui::PopStyleVar(7);
    return changed;
}

// ---- the bug report over a match (bots_panel.h bug_report_env)
bool bug_report_ui(bug_report_env& e) {
    using namespace ui;
    s = e.scale; font = e.font;
    ImGuiIO& io = ImGui::GetIO();
    ImVec2 D = io.DisplaySize;
    bool save = false;
    e.hovered = false;
    if (e.show_button && !*e.open) {
        // in MCC's footer row (Back's line and height), right-aligned on its frame's margin (ui_layout.h), the stock
        // buttons' dark fill and blue frame; the key that opens it too. Placed on MCC's back buffer, mapped to the window.
        ImDrawList* dl = ImGui::GetForegroundDrawList();
        float bw = e.bb_w > 0 ? e.bb_w : D.x, bh = e.bb_h > 0 ? e.bb_h : D.y, kx = D.x / bw, ky = D.y / bh;
        float fs = size(BODY), ks = size(SMALL);
        float need = font->CalcTextSizeA(fs, 1e9f, 0, "Report bot bug").x + px(20 + 24 + 44 + 14);
        ui_rect r = bug_button_rect(bw, bh, need / kx);
        ImVec2 a(r.x0 * kx, r.y0 * ky), b(r.x1 * kx, r.y1 * ky);
        float h = b.y - a.y;
        if (fs > h * 0.62f) fs = h * 0.62f;
        if (ks > h * 0.5f) ks = h * 0.5f;
        bool hov = io.MousePos.x >= a.x && io.MousePos.x <= b.x && io.MousePos.y >= a.y && io.MousePos.y <= b.y;
        dl->AddRectFilled(a, b, hov ? IM_COL32(24, 52, 74, 235) : IM_COL32(10, 22, 33, 215));
        dl->AddRect(a, b, hov ? IM_COL32(150, 215, 250, 255) : IM_COL32(78, 132, 168, 230), 0, 0, hov ? 2.0f : 1.2f);
        dl->AddText(font, fs, ImVec2(a.x + px(20), a.y + (h - fs) * 0.5f), TEXT, "Report bot bug");
        ImVec2 k0(b.x - px(14) - px(44), a.y + h * 0.2f), k1(b.x - px(14), b.y - h * 0.2f);
        dl->AddRect(k0, k1, IM_COL32(170, 200, 215, 220), px(3), 0, 1.2f);
        ImVec2 kt = font->CalcTextSizeA(ks, 1e9f, 0, "F9");
        dl->AddText(font, ks, ImVec2((k0.x + k1.x - kt.x) * 0.5f, (k0.y + k1.y - kt.y) * 0.5f), TEXT2, "F9");
        if (hov) { e.hovered = true; if (ImGui::IsMouseClicked(0)) *e.open = true; }
    }
    if (!*e.open)
        return false;
    // the window: what went wrong, typed by the player; the match recording goes with it
    static bool was_open;
    bool first = !was_open;
    float W = px(680);
    ImGui::GetBackgroundDrawList()->AddRectFilled(ImVec2(0, 0), D, IM_COL32(0, 4, 8, 120));   // the game, dimmed
    ImGui::SetNextWindowPos(ImVec2(D.x * 0.5f, D.y * 0.45f), ImGuiCond_Always, ImVec2(0.5f, 0.5f));
    ImGui::SetNextWindowSize(ImVec2(W, 0));
    ImGui::SetNextWindowFocus();
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(px(28), px(24)));
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(px(10), px(8)));
    ImGui::PushStyleVar(ImGuiStyleVar_FrameRounding, px(2));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowRounding, 0.0f);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowBorderSize, 1.0f);
    ImGui::PushStyleColor(ImGuiCol_WindowBg, v4(BG));
    ImGui::PushStyleColor(ImGuiCol_Border, v4(LINE));
    ImGui::PushStyleColor(ImGuiCol_Text, v4(TEXT));
    ImGui::PushStyleColor(ImGuiCol_FrameBg, v4(SURF));
    ImGui::PushStyleColor(ImGuiCol_FrameBgHovered, v4(SURF2));
    ImGui::PushStyleColor(ImGuiCol_FrameBgActive, v4(SURF2));
    ImGui::Begin("##bug_report", nullptr, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove |
                 ImGuiWindowFlags_NoCollapse | ImGuiWindowFlags_NoScrollbar | ImGuiWindowFlags_NoSavedSettings);
    ImVec2 wp = ImGui::GetWindowPos();
    ImGui::GetWindowDrawList()->AddRectFilled(wp, ImVec2(wp.x + W, wp.y + px(3)), ACCENT);   // MCC's blue top edge
    float inner = ImGui::GetContentRegionAvail().x;
    ImGui::PushTextWrapPos(ImGui::GetCursorPosX() + inner);
    push(TITLE);
    ImGui::TextUnformatted("Report a bot problem");
    pop();
    muted("Say what the bots did wrong and where. This match's recording is saved with your report, so the moment "
          "can be found and fixed.");
    ImGui::Dummy(ImVec2(0, px(6)));
    caption("What happened");
    if (first) ImGui::SetKeyboardFocusHere();
    push(BODY);
    ImVec2 box(inner, px(170));
    ImVec2 at = ImGui::GetCursorScreenPos();
    ImGui::InputTextMultiline("##bug_text", e.text, (size_t)e.text_n, box, ImGuiInputTextFlags_WordWrap);
    if (!e.text[0])                                           // a hint while it is empty
        ImGui::GetWindowDrawList()->AddText(ImVec2(at.x + px(10), at.y + px(8)), TEXT3,
                                            "Example: two bots kept running into the rail by red base");
    pop();
    char count[32]; sprintf_s(count, "%d / %d", (int)strlen(e.text), e.text_n - 1);
    push(SMALL);
    float cw = ImGui::CalcTextSize(count).x;
    pop();
    muted("Ctrl+Enter saves, Esc cancels.", false);
    ImGui::SameLine(inner - cw + ImGui::GetStyle().WindowPadding.x);
    muted(count, false);
    ImGui::Dummy(ImVec2(0, px(8)));
    float bw = px(170);
    bool empty = !e.text[0];
    ImGui::SetCursorPosX(ImGui::GetCursorPosX() + inner - 2 * bw - px(10));
    if (button("Cancel", SECONDARY, ImVec2(bw, px(46))) || esc_pressed()) *e.open = false;
    ImGui::SameLine(0, px(10));
    ImGui::BeginDisabled(empty);
    if (button("Save report", PRIMARY, ImVec2(bw, px(46))) ||
        (!empty && io.KeyCtrl && (ImGui::IsKeyPressed(ImGuiKey_Enter) || ImGui::IsKeyPressed(ImGuiKey_KeypadEnter)))) {
        save = true;
        *e.open = false;
    }
    ImGui::EndDisabled();
    if (empty && ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled))
        ImGui::SetTooltip("Type what went wrong first");
    ImGui::PopTextWrapPos();
    e.hovered = true;                                         // the window is up: every click and key is ours
    // (upstream 0.3.0, build 20261116-2330) the pad comes round at the edges here too
    ImGui::NavMoveRequestTryWrapping(ImGui::GetCurrentWindow(), ImGuiNavMoveFlags_LoopY | ImGuiNavMoveFlags_LoopX);
    ImGui::End();
    ImGui::PopStyleColor(6);
    ImGui::PopStyleVar(5);
    was_open = *e.open;
    return save;
}
