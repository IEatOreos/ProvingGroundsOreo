// bots_panel.h: the BOTS panel and the roster it edits: the exact bots that join the next match, by
// name, team, difficulty and play style. Saved in botcore.ini (bot=team,tier,style,name lines);
// tools/play.py adds them when the match loads and tools/live_bots.py gives each its difficulty and
// style. Pure Dear ImGui: botcore's overlay draws it over the lobby, native/panel_preview.cpp draws it
// offscreen for checks.
#pragma once
#include <stdint.h>
#include <stdio.h>

struct ImFont;

#define HB_ROSTER_MAX 15        // the game holds 16 players: you and 15 bots
#define HB_TEAMS_MAX 8
#define HB_STYLE_ANY 8          // the brain deals a play style (was 7 before Wheelman, Nov 13; saved as words, not numbers)
#define HB_STYLES 9             // rusher .. sniper, wheelman, any
#define HB_TIER_SCALING 4       // hb_bot.tier: Scaling (brain/scaling.py)
#define HB_TIER_DEMON 5         // hb_bot.tier: Demon (custom: fixed Legendary under its own name)
#define HB_TIER_BLIND 6         // hb_bot.tier: Blind (custom, Nov 10: Legendary, its aim and hands drawn per bot)
#define HB_TIER_TACTICIAN 7     // hb_bot.tier: Tactician (custom, Nov 10: Legendary's brain, hands Heroic-Legendary)
#define HB_TIER_MYTHIC 8        // hb_bot.tier: Mythic (custom, Nov 13: Legendary, hands halfway to Demon, Demon's eyes)
#define HB_TIER_NOBLE 9         // hb_bot.tier: Noble (custom, Nov 20: the testing difficulty, Demon's base under its own
                                // name: brain/profiles.py NOBLE; in game only, not on the Service Record site)
#define HB_TIER_EXPERIMENTAL 10 // hb_bot.tier: Experimental (custom, Dec 3: Noble's base under its own name, trained from
                                // its live matches against Noble: brain/profiles.py EXPERIMENTAL; in game only)
#define HB_TIERS 11
#define HB_STYLE_WHEELMAN 7     // (custom, Nov 14) the Wheelman play style: never a Demon's (it drives no Warthog,
                                // Mongoose or Ghost: brain/profiles.py make_profile); (Nov 18) nor a Mythic's, which plays by
                                // Demon's rules (profiles.demon_rules, mythic_profile); (Nov 20) nor a Noble's, a Demon
static inline bool hb_style_fits(int tier, int style) {
    return !((tier == HB_TIER_DEMON || tier == HB_TIER_MYTHIC || tier == HB_TIER_NOBLE || tier == HB_TIER_EXPERIMENTAL)
             && style == HB_STYLE_WHEELMAN);
}

struct hb_bot {
    char name[16];              // up to 15 characters, the game's name field
    uint8_t team;               // 0 red, 1 blue, 2.. (Halo 3 / Reach colour order)
    uint8_t tier;               // 0 Easy (novice) .. 3 Legendary (top), 4 Scaling (brain/scaling.py), 5 Demon (custom:
                                // fixed Legendary under its own name, brain/profiles.py)
    uint8_t style;              // 0..7 brain/profiles.py PERSONALITIES order (7 Wheelman), 8 any
};

struct hb_roster {
    int n;
    int teams;                  // team cards shown (2..8); bots keep their team when cards are hidden
    hb_bot bot[HB_ROSTER_MAX];
};

struct bots_panel_env {
    hb_roster* roster;
    uint32_t* enabled;          // bots join at all
    uint32_t* difficulty;       // the last "for everyone" choice, 0..3, 4 mixed, 5 scaling, 6 demon, 7 blind, 8 tactician,
                                // 9 mythic, 10 noble
    uint32_t* lidar_mode;       // mapping bots instead of fighters
    uint32_t* lidar_players;    // players in all in LiDAR mode (2..16)
    uint32_t* collector;        // records the player each match for the Observer (tools/collector.py); may be null
    int title;                  // the lobby's game: 1 CE, 2 H2, 3 H3, 5 Reach, 6 H2A, 7 H4
    float scale;                // px per 1080p unit: MCC's fitted menu page (ui_layout.h mcc_content)
    ImFont *f_title, *f_head, *f_body, *f_small;
    bool* open;
    // makes a texture from RGBA pixels for the profile view's pictures (game logos, bot looks); null: no pictures
    unsigned long long (*make_texture)(int w, int h, const unsigned char* rgba);   // (an ImTextureID: the SRV)
    // draws a character model (native/model_view.h mv_render on the caller's device) for the profile view's 3D bot;
    // and whether a model has a region's permutation (mv_has). null: no 3D view
    unsigned long long (*render_model)(const wchar_t* path, const struct mv_pick* picks, int n, const struct mv_colors& c,
                                       float yaw, int w, int h);
    bool (*model_has)(const wchar_t* path, const char* region, const char* perm);
    void (*model_zoom)(float zoom);      // mv_set_zoom: how close the profile view frames the bot (null: whole figure)
    void (*model_head)(float out[3]);    // mv_head: where the last model draw put the head (the armor effects; null: none)
    void (*model_headroom)(float share); // mv_set_headroom: room above the head for an armor effect (null: none)
    uint32_t* sounds;           // the panel's sound volume, 0-100 (0: off; botcore.ini sounds=); may be null
    void (*play_sound)(int kind, uint32_t volume);   // plays a PS_ sound (overlay.cpp: from memory); null: none
    bool pad;                   // the last input was the pad: prompts name its buttons (B, not Esc)
    uint32_t* scale_games;      // Scaling difficulty: how many of his last games it averages (1-20); may be null
    uint32_t* matchmaking;      // Bot Matchmaking on (hb_matchmaking; botcore.ini matchmaking=); may be null
};

// the panel's sounds (bots_panel.cpp panel_sounds): the focus moved (keys or pad), a control pressed, back (Esc, the
// pad's B), the panel opened, a save that failed
enum { PS_MOVE, PS_SELECT, PS_BACK, PS_OPEN, PS_ERROR };
int panel_sound_wav(int kind, uint32_t volume, char* out, int cap);   // the WAV in out; its bytes (0: none)

// Draws the panel (call between ImGui::NewFrame and Render); true when the settings changed.
bool bots_panel(bots_panel_env& e);
// The Python that runs the brain and the tools, as a command: an install's own (<root>\python\python.exe, quoted),
// else "python" from PATH (a developer's copy)
void hb_python(const wchar_t* root, wchar_t* out, size_t cap);

// roster operations (also used by botcore.cpp's settings migration and the preview's self-test)
int  roster_max_teams(int title);              // Halo: CE team games have two teams
void roster_fill(hb_roster& r, int teams, int per_team, int tier, int style, uint32_t seed);
bool roster_add(hb_roster& r, int team, int tier, int style, uint32_t seed);
void roster_remove(hb_roster& r, int i);
void roster_balance(hb_roster& r);
void roster_shuffle(hb_roster& r, uint32_t seed);
void roster_rename_all(hb_roster& r, uint32_t seed);
void roster_name(hb_roster& r, int i, uint32_t seed);   // a fresh name, unique in the roster: a free one of the
                                                         // install's 15 bots first (bots_panel_profiles), else made up
void bots_panel_profiles(const wchar_t* path);           // load native\bin\bot_profiles.ini (brain/looks.py)
// The Settings tab's re-roll: this install's bots drawn again, 15 new names, look seeds and clan tags, with how they
// suit up: experience 0 Original (only what each game shipped with, docs/research/13) or 1 Modern (everything MCC
// adds), and how many wear armor effects: 0 none, 1 rare, 2 common, 3 frequent. Writes bot_profiles.ini (lines
// experience=, effects=, bot=<name>,<seed>,<clan>) and loads it; the brain (brain/looks.py) dresses the bots from it.
bool profiles_reroll(const wchar_t* path, int experience, int effects, uint32_t seed, int species = 1,
                     int elite_share = -1);   // species: 0 Spartans only, 1 mixed (elite_share %, -1 each game's own), 2 Elites only
int  profiles_count();
const char* profile_name(int i);
const char* profile_clan(int i);                        // "" for a bot in no clan
const char* profile_clan_of(const char* name);          // the clan tag of the profile of that name, or ""
int  profile_over_get(int i, const char* key);          // a look set by hand in the bot editor ("h3.primary"), or -1
void profile_over_set(int i, const char* key, int v);   // set it (v >= 0) or clear it (v < 0); not saved
bool profiles_save();                                   // write the profiles as held (names, clans, hand-set looks)
int  profiles_experience();                             // 0 Original, 1 Modern
int  profiles_effects();                                // 0 none, 1 rare, 2 common, 3 frequent
int  profiles_species();                                // 0 Spartans only, 1 mixed, 2 Elites only (the re-roll)
int  profiles_elite_share();                            // mixed: the percent rolled Elite, -1 each game's own mix
int  roster_on_team(const hb_roster& r, int team);
int  roster_mixed_tier(int k);                          // "Mixed": Normal, Easy, Heroic, Legendary, Demon, Blind in turn
int  roster_difficulty_tier(uint32_t difficulty, int k); // a "for everyone" difficulty as the k-th bot's tier
const char* team_name(int team);
uint32_t team_colour(int team);                         // the panel's team colour (IM_COL32)
const char* tier_name(int tier);
const char* tier_key(int tier);                         // novice average strong top (brain/profiles.py), scaling, demon
const char* style_name(int style);                      // rusher .. sniper, any (brain/profiles.py)

// botcore.ini lines: "roster=1", "teams=N", "bot=<team>,<tier key>,<style key>,<name>" (tools/botctl.py reads
// them too); parse returns true when the line was a roster line. Firefight's own lists, all on your team, are written
// with a prefix (no teams line): Reach's (up to 7 bots) "ff": "ffroster=1", "ffbot=..."; ODST's (up to 3) "od":
// "odroster=1", "odbot=..." (upstream 0.3.0's split, Nov 24)
bool roster_parse_line(const char* line, hb_roster& r);
void roster_write(FILE* f, const hb_roster& r, const char* prefix = "");

// Bot Matchmaking (custom, Nov 10): a pool of bots, any number, each match's seats filled from it in queue order like a
// name-queue file. native\bin\bot_pool.txt: one name per line (made on first use: the 15 profiles, then made-up names,
// 60 in all); native\bin\bot_pool_saved.ini: the queue position and each bot's saved difficulty and play style (set in
// the inspector while it is on). On (1, the default) roster_name takes the next free pool name, and a bot's saved
// settings come with it; after each match with bots botcore asks overlay.cpp to seat the next bots (bot_pool_rotate).
// botcore.ini matchmaking=0|1.
extern uint32_t hb_matchmaking;
void bot_pool_load(const wchar_t* dir);                 // (re)read the pool and the saved settings from dir (native\bin\)
bool bot_pool_save();                                   // write bot_pool_saved.ini (queue position, saved bots)
int  bot_pool_size();
int  bot_pool_saved_count();
const char* bot_pool_upcoming(int k);                   // the k-th name from the queue position ("" past the end)
bool bot_pool_saved_of(const char* name, int* tier, int* style);   // its saved difficulty and play style
void bot_pool_remember(const hb_bot& b);                // save b's difficulty and play style to its name, written now
void bot_pool_forget(const char* name);                 // back to the defaults ("for everyone"), written now
// the next bots in the seats, teams kept: the pool re-read, each seat the next free name; a bot's saved settings,
// else the seats' shared difficulty (or the "for everyone" one) and any play style. Returns the seats filled
int  bot_pool_rotate(hb_roster& r, uint32_t difficulty);
bool bot_pool_has(const char* name);
bool bot_pool_swap(hb_roster& r, int i, uint32_t difficulty);   // seat i: the next pool bot in (the lobby's bot menu)
// (custom, Nov 11) the lobby's bot card, full screen: MCC's Player Details for a bot (its name, emblem, difficulty, play
// style, team, its armor in 3D in the lobby's game). False once closed (Back, Esc, the pad's B)
bool bot_card(bots_panel_env& e, const hb_bot& b);
// (custom, Nov 17) a bot's Reach figure in 3D, its own look, for Project Noble's player card (0: none yet)
unsigned long long bot_figure(bots_panel_env& e, const char* name, float yaw, int w, int h);
unsigned long long person_figure(bots_panel_env& e, const char* name, float yaw, int w, int h);   // a person: the
                                                     // player's own Spartan (Armory-dressed), else Reach's default
void bot_pool_rename(const char* from, const char* to);   // its bot_pool.txt line and saved settings follow (the editor)
// (custom, Nov 13) bot_pool.txt "Name*5": one bot, 5 turns spread through the queue. Parties: bots whose profiles share a
// clan tag; bot_pool_rotate pulls a seated bot's clanmates into the next seats 85% of the time, then deals the seats'
// bots to teams by points (the team sizes kept, a party as one block, the people of the last match counted: tools/play.py
// writes native\bin\bot_pool_humans.txt, human=<team> lines; none: one on Red). Two teams: the smallest gap, then the
// Demons stacked (2+ apart) 60%, spread 40%; more teams: as close as a quick deal and swaps get
// (Nov 23, the owner) the points are now skill ratings (skill_rating.h): a bot its own, saved by name within its
// difficulty's range (Easy 400 to Noble 1700), a person 1600 unless they have one
int  bot_pool_humans(int team);                         // the people on that team in the last match
int  roster_team_points(const hb_roster& r, int team);  // its bots' ratings and its people's
// (Nov 23) the player's rating and each friend's (in the order of bot_pool_matchmake's people) for the lobbies
// bot_pool_matchmake deals; other lobbies count every person at 1600
void bot_pool_set_people_ratings(int me, const int* friends, int n);
// (Nov 16) pinned[i]: seat i keeps its team (Project Noble's invited party, all on the person's team); null: none
void roster_point_balance(hb_roster& r, const int humans[HB_TEAMS_MAX], uint32_t& rng, const uint8_t* pinned = nullptr);
void bot_pool_seed(uint32_t s);                         // (tests) the parties' and the deal's random draws
// (custom, Nov 16) the owner: "choose between a bot text file formatted for 4v4 or 8v8", "clan parties to be up to 4 or
// up to 8", clans "trump team balance" with the teams "always balanced", no clan member of theirs on his team. The pool
// is read from bot_pool_4v4.txt or bot_pool_8v8.txt, both made from bot_pool.txt (the file the owner edits) whenever it
// changes: each clan's bots kept together in parties of up to 4 / 8, the parties spread out through the file (about 1 in
// 4 placed next to another clan's, so clans meet). Each format keeps its own queue position. botcore.ini pool_format=4|8.
// A lobby never takes more of a clan than fit whole on one team; Balance teams evens the sizes counting the people, keeps
// each clan on one team (the team without people first), then deals the points; a clan too big for any team: Bot
// Matchmaking swaps its extra bots for the next pool bots, else it is split and roster_balance_note says so
extern uint32_t hb_pool_format;                         // 4 or 8
void bot_pool_set_format(uint32_t fmt);                 // read that format's file (its own queue position)
int  bot_pool_reshuffle();                              // Settings "Reshuffle clans": both files made again, a new spread;
                                                        // the clans, -1 the files not written
const char* roster_balance_note();                      // the last balance's split or swap, "" none
// (custom, Nov 16) Project Noble (proving_grounds.cpp): a matchmade lobby of two teams of size (4 or 8) players, the
// person on party_team: their invited party pinned there, keep_pct% of the last lobby's clans and lone bots kept, the
// rest from the pool (clans whole), teams dealt by points. pinned[i]: seat i is the party's. Returns the new bots.
// (Nov 17) people: the other people in the lobby (friends who joined), npeople of them, each the team MCC has them on
// (0 / 1) or -1 not known: each takes a bot's seat on their team, counted in the points; a -1 is counted on the team
// with fewer people (as matchmaking would put them) and written back
int  bot_pool_matchmake(hb_roster& r, int size, const char (*party)[16], int nparty, int party_team, int keep_pct,
                        uint32_t difficulty, uint8_t pinned[HB_ROSTER_MAX], int* people = nullptr, int npeople = 0,
                        int nteams = 2);         // (Nov 24: Multi Team's 4 teams of `size`)
int  bot_pool_names(char (*out)[16], int cap);          // the pool's bots, each once, in its order
unsigned char* hb_image_rgba(const wchar_t* path, int* w, int* h);   // PNG / JPEG as RGBA, malloc'd; nullptr: unreadable

// (custom, Nov 11) every bot can be dressed: the Settings tab's profiles are the lobby's bots, any of them opened in the
// bot editor gets a profile (bot_profiles.ini, after the install's 15; up to 1024; the re-roll keeps them)
int  profile_index(const char* name);                   // its profile, or -1
int  profile_ensure(const char* name);                  // its profile, made (and written) with the look it has now
uint32_t name_look_seed(const char* name);              // brain/looks.py seed_of for a bot with no profile (CRC-32)

// (custom, Nov 11) the lobby's bot rows (overlay.cpp draw_session): a bot's MCC emblem picture as a texture (0: not
// there yet: drawn in the background, tools/looks_export.py --emblems); bot_emblems_frame once a frame
unsigned long long bot_emblem(const char* name, unsigned long long (*make)(int w, int h, const unsigned char* rgba));
void bot_emblems_frame();
// (custom, Nov 17) the person's own emblem from MCC's five numbers for it (brain/emblems.py --draw in the background); 0
// until drawn
unsigned long long player_emblem(const int32_t ids[5], unsigned long long (*make)(int w, int h, const unsigned char* rgba));

// (custom, Nov 11) MCC's nameplates (the card behind a player's name): its catalog and PNGs from MCC's own folder
// (<MCC>\Data\UI\playercustomization.xml, NamePlates\Images); mcc_root nullptr: the running MCC's (botcore at start)
void nameplates_load(const wchar_t* mcc_root);
int  nameplates_count();
const wchar_t* nameplates_from();                       // the MCC folder they were read from (or why none), for the log
bool mcc_root_of(const wchar_t* exe, wchar_t* out, size_t cap);   // <MCC>\ from its exe's path, in any case
int  nameplate_id_at(int k);                            // the k-th in MCC's order, -1 past the end
int  nameplate_index(int id);                           // its place in that order, -1 when not one
bool nameplate_team(int id);                            // MCC tints it in the team's colour (the plain ones)
int  bot_nameplate(const char* name);                   // the bot's: picked in the editor, else drawn from its name; -1 none
unsigned long long nameplate_tex(int id, unsigned long long (*make)(int w, int h, const unsigned char* rgba));
bool nameplate_decode(int id, int* w, int* h);          // (tests: its PNG reads)

// (custom, Nov 11) MCC's account ranks (native\bin\ranks, tools/mcc_ranks.py from MCC's pak, run in the background when
// missing): a bot's tour (1-11, 11 the eagle) and level (1-30, 0 on the eagle) from its name within its difficulty's
// tours (Demon the top two); its badge (the tour's shield, the level's insignia on it), h px high at c
void ranks_frame();
int  ranks_count();                                     // tours read, 0: not yet
const char* rank_level_name(int level);                 // "Colonel"
void bot_rank(const char* name, int tier, int* tour, int* level);
void rank_badge(struct ImDrawList* dl, struct ImVec2 c, float h, int tour, int level, float alpha = 1.0f);

// The bug report over a match: with MCC's pause menu up, a "Report bot bug" button; it (or F9) opens the report window.
// overlay.cpp saves what was typed (logs/bug_reports/<time>/report.json); the brain adds the match recording.
struct bug_report_env {
    float scale;                // px per 1080p unit: MCC's fitted menu page (ui_layout.h mcc_content)
    ImFont* font;
    bool show_button;           // the pause menu is up
    bool* open;                 // the report window
    char* text; int text_n;     // the description being typed
    bool hovered;               // out: the mouse is on the button or the window (its clicks are ours)
    float bb_w, bb_h;           // MCC's back buffer (its menus are laid out on it; 0 = the window's size)
};
// Draws the button and the window (between ImGui::NewFrame and Render); true when Save report was pressed.
bool bug_report_ui(bug_report_env& e);
