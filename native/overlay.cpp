// overlay.cpp: the "BOTS" tile and settings panel, drawn by botcore.dll over MCC's Halo CE custom
// game lobby (the lobby is a Scaleform movie, so we cannot add a real tile; docs/research/08).
// D3D11 Present hook + Dear ImGui (MIT). The icon is our own vector drawing (a Spartan helmet
// with an active-camo shimmer), no game art is used or shipped.
#include <windows.h>
#include <mmsystem.h>
#include <xinput.h>
#include <d3d11.h>
#include <dxgi.h>
#include <math.h>
#include <stdio.h>
#include <time.h>
#include "shared.h"
#include "model_view.h"
#include "bots_panel.h"
#include "proving_grounds.h"
#include "ui_layout.h"
#include "third_party/minhook/include/MinHook.h"
#include "third_party/imgui/imgui.h"
#include "third_party/imgui/imgui_impl_win32.h"
#include "third_party/imgui/imgui_impl_dx11.h"

extern hb_shared* g_shm;
extern hb_roster g_roster;           // botcore.cpp: the BOTS panel's list
extern hb_roster g_ff_roster, g_od_roster;   // botcore.cpp: Firefight's lists (Reach: up to 7 bots; ODST: 3), yours
extern uint32_t g_collector;         // botcore.cpp: the brain records the player (Data collector)
extern uint32_t g_scale_games;       // botcore.cpp: Scaling difficulty's games averaged
extern uint32_t g_sounds;            // botcore.cpp: the BOTS panel's sound volume, 0-100 (0 off)
extern uint32_t g_sessionbots;       // botcore.cpp: a lobby bot in MCC's own session list (session_watch.cpp test)
void logf(const char* fmt, ...);
void save_settings();
extern IMGUI_IMPL_API LRESULT ImGui_ImplWin32_WndProcHandler(HWND, UINT, WPARAM, LPARAM);

typedef HRESULT(__stdcall* present_fn)(IDXGISwapChain*, UINT, UINT);
typedef HRESULT(__stdcall* resize_fn)(IDXGISwapChain*, UINT, UINT, UINT, DXGI_FORMAT, UINT);
static present_fn o_present;
static resize_fn o_resize;
static ID3D11Device* g_dev;
static ID3D11DeviceContext* g_ctx;
static ID3D11RenderTargetView* g_rtv;
static HWND g_hwnd;
static WNDPROC o_wndproc;
static bool g_ready, g_panel, g_show_tile, g_hover_tile;
static volatile bool g_pad_held;         // the pad kept from MCC (h_xinput_get)
static bool g_pad_last;                  // the last input was the pad (the prompts say its buttons)
static bool g_popup_before;              // a list or dialog was open in the panel the frame before
static uint8_t* g_exe;
// (custom, Nov 12) ImGui is not thread safe and MCC uses it from two threads: h_present draws on MCC's render thread,
// wndproc feeds it the mouse and keys on MCC's window thread. Unguarded, a click landing while a frame read ImGui's
// input queue tore it, and ImGui's own check failed ("i >= 0 && i < Size": the C runtime's assert, which closed MCC
// with no crash report). Live Nov 11: MCC closed on the BOTS panel's Remove all, before the list was saved; a scratch
// driver of the real panel with a second thread sending a 1000 Hz mouse failed that check within 1-6 s, and not in
// 150 s runs with this lock. Held around every use of ImGui on either thread, never while MCC's own window procedure runs
static CRITICAL_SECTION g_imgui_lock;
static bool g_overlay_off;               // (custom, Nov 12) three faults while drawing: no overlay until MCC restarts

// (custom, Nov 12) a failed ImGui check (native/imgui_checks.h: botcore.dll's IM_ASSERT): logged once a place, and MCC
// goes on (the C runtime's assert dialog closed it). A fault that follows is the overlay's to catch (h_present, wndproc)
void hb_imgui_assert(const char* expr, const char* file, int line) {
    static const char* seen_file[32];
    static int seen_line[32], seen = 0;
    for (int k = 0; k < seen; k++) if (seen_line[k] == line && seen_file[k] == file) return;
    if (seen < 32) { seen_file[seen] = file; seen_line[seen++] = line; }
    const char* f = strrchr(file, '\\');
    logf("imgui check failed: %s (%s:%d)", expr, f ? f + 1 : file, line);
}

// Which screen is open, from the files MCC opens (tools: native/filemon.cpp). Opening a custom
// game lobby loads Data\UI\Screens\MultiplayerCustomGame.gfx and, within ~60 ms, that title's
// variants (halo1\game_variants\... for CE). Leaving loads every title's variants (halo2\...) or
// another screen movie. MCC 1.3528: byte [exe+0x4000B8C+0x11] is 0 in menus, 1 in a game.
typedef HANDLE(WINAPI* createfile_fn)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
// The files tell which title's lobby was opened last; whether it is still on screen (not left,
// not covered by the carnage report or a menu) is checked on the frame itself (probe_lobby).
static createfile_fn o_createfile;
static volatile LONG g_session;      // title of the last custom game lobby opened: 1 CE, 2 Halo 2
                                     // Classic, 3 Halo 3, 5 Reach, 6 H2A, 7 H4, 8 ODST (the titles with bots), 4 any other, 0 none
static volatile DWORD g_lobby_gfx_at;
static volatile LONG g_ff_lobby;     // the lobby last opened is Firefight's (FirefightCustomGame.gfx): Reach's 8 players, ODST's 4
static bool bots_title(LONG t) { return t >= 1 && t <= 8 && t != 4; }
extern int hb_panel_firefight;   // (bots_panel.cpp: the roster's cap, Firefight's 7 bots in Reach, 3 in ODST)
static const wchar_t* wcsistr(const wchar_t* s, const wchar_t* f) {   // (MCC opens some screens in lower case)
    for (; *s; s++) {
        const wchar_t *a = s, *b = f;
        while (*a && *b && towlower(*a) == towlower(*b)) { a++; b++; }
        if (!*b) return s;
    }
    return nullptr;
}

static LONG title_of(LPCWSTR name) {
    if (wcsstr(name, L"halo1\\")) return 1;
    if (wcsstr(name, L"halo2\\")) return 2;
    if (wcsstr(name, L"halo3\\")) return 3;
    if (wcsstr(name, L"haloreach\\")) return 5;
    if (wcsstr(name, L"groundhog\\")) return 6;
    if (wcsstr(name, L"halo4\\")) return 7;
    if (wcsstr(name, L"halo3odst\\")) return 8;
    return 4;
}

static HANDLE WINAPI h_createfile(LPCWSTR name, DWORD a, DWORD s, LPSECURITY_ATTRIBUTES sa, DWORD c, DWORD f, HANDLE t) {
    if (name) {
        menu_route_file(name);                   // (Nov 23: the menu route's checkpoints, menu_route.cpp)
        static int logged;                       // the files a lobby opens (evidence for new titles)
        if (g_lobby_gfx_at && GetTickCount() - g_lobby_gfx_at < 3000 && logged < 60 && !wcsstr(name, L"\\Screens\\")) {
            logged++;
            logf("lobby file %ls", name);
        }
        if (wcsstr(name, L"\\Screens\\")) {
            if (wcsistr(name, L"MultiplayerCustomGame.gfx")) { g_lobby_gfx_at = GetTickCount(); g_ff_lobby = 0; hb_panel_firefight = 0; }
            else if (wcsistr(name, L"FirefightCustomGame.gfx")) { g_lobby_gfx_at = GetTickCount(); g_ff_lobby = 1; hb_panel_firefight = 1; }
        } else if (wcsstr(name, L"game_variants\\") || wcsstr(name, L"\\maps\\info\\")) {
            LONG title = title_of(name);
            if (g_lobby_gfx_at && GetTickCount() - g_lobby_gfx_at < 1500) {   // the lobby's own title
                g_session = title;
                g_lobby_gfx_at = 0;
                logf("lobby title %ld", title);
            } else if (title != g_session) {
                g_session = 0;                                                  // other titles: we left
            }
        }
    }
    return o_createfile(name, a, s, sa, c, f, t);
}

int mcc_lobby_title() { return (int)g_session; }   // (custom, Nov 16) the last lobby's title (lobby_test.cpp)
// (upstream 0.3.0, build 20261114-0323) the Firefight lobby's own list: ODST's (title 8), else Reach's (bots_panel.cpp
// decides its cap the same way); session_watch.cpp reads it too
hb_roster& hb_ff_list() { return g_session == 8 ? g_od_roster : g_ff_roster; }
static int ff_players() { return g_session == 8 ? 4 : 8; }   // (you included)

int mcc_menu_state() {               // 0 menus, 1 in a game, -1 unknown (used by botcore.cpp)
    __try { return g_exe ? g_exe[0x4000B8C + 0x11] : -1; }
    __except (EXCEPTION_EXECUTE_HANDLER) { return -1; }
}

// Is the lobby's tile row on screen? Every few frames, copy two thin vertical strips of the back
// buffer where the stock OPTIONS and START tiles have their left frame line, and look for that
// light-blue line down most of the tile height. Anything covering the lobby (carnage report,
// another menu after Back) breaks it, which the file signals above cannot see.
static ID3D11Texture2D* g_probe;
static UINT g_probe_h;
static DXGI_FORMAT g_probe_fmt;
static bool g_lobby_visible;
static const int PROBE_MISSES = 6;       // (upstream 0.3.0) misses in a row before the lobby counts as gone (probe_lobby)

static bool frame_pixel(const uint8_t* p, DXGI_FORMAT f) {
    int r, g, b;
    if (f == DXGI_FORMAT_B8G8R8A8_UNORM || f == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB) { b = p[0]; g = p[1]; r = p[2]; }
    else if (f == DXGI_FORMAT_R10G10B10A2_UNORM) {
        uint32_t v = *(const uint32_t*)p; r = (v & 1023) >> 2; g = ((v >> 10) & 1023) >> 2; b = ((v >> 20) & 1023) >> 2;
    } else { r = p[0]; g = p[1]; b = p[2]; }
    // stock frame (78,132,168) .. focused (110,200,250); the Halo 3 lobby draws its frames dark,
    // about (34,57,69): bluish is enough, the probe still wants a line down both tile edges
    return b > 55 && b > r + 25 && g > r + 15;
}

static bool white_pixel(const uint8_t* p, DXGI_FORMAT f) {   // (MCC's title letters)
    int r, g, b;
    if (f == DXGI_FORMAT_B8G8R8A8_UNORM || f == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB) { b = p[0]; g = p[1]; r = p[2]; }
    else if (f == DXGI_FORMAT_R10G10B10A2_UNORM) {
        uint32_t v = *(const uint32_t*)p; r = (v & 1023) >> 2; g = ((v >> 10) & 1023) >> 2; b = ((v >> 20) & 1023) >> 2;
    } else { r = p[0]; g = p[1]; b = p[2]; }
    return r > 200 && g > 200 && b > 200;
}

// (Nov 21) the letter-white pixels of a box of the back buffer (the custom game lobby's title), 0 when not read
static ID3D11Texture2D* g_white_tex;
static UINT g_white_w, g_white_h;
static DXGI_FORMAT g_white_fmt;
static UINT white_count(ID3D11Texture2D* back, const D3D11_TEXTURE2D_DESC& bd, ui_rect r) {
    UINT l = (UINT)r.x0, t = (UINT)r.y0, w = (UINT)(r.x1 - r.x0), h = (UINT)(r.y1 - r.y0);
    if (!w || !h || l + w > bd.Width || t + h > bd.Height || bd.SampleDesc.Count != 1) return 0;
    if (!g_white_tex || g_white_w != w || g_white_h != h || g_white_fmt != bd.Format) {
        if (g_white_tex) g_white_tex->Release();
        D3D11_TEXTURE2D_DESC sd{};
        sd.Width = w; sd.Height = h; sd.MipLevels = 1; sd.ArraySize = 1; sd.Format = bd.Format;
        sd.SampleDesc.Count = 1; sd.Usage = D3D11_USAGE_STAGING; sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        g_white_tex = nullptr;
        g_dev->CreateTexture2D(&sd, nullptr, &g_white_tex);
        g_white_w = w; g_white_h = h; g_white_fmt = bd.Format;
    }
    if (!g_white_tex) return 0;
    D3D11_BOX box{ l, t, 0, l + w, t + h, 1 };
    g_ctx->CopySubresourceRegion(g_white_tex, 0, 0, 0, 0, back, 0, &box);
    D3D11_MAPPED_SUBRESOURCE m;
    if (FAILED(g_ctx->Map(g_white_tex, 0, D3D11_MAP_READ, 0, &m))) return 0;
    UINT n = 0;
    for (UINT y = 0; y < h; y++)
        for (UINT x = 0; x < w; x++) n += white_pixel((const uint8_t*)m.pData + y * m.RowPitch + x * 4, bd.Format);
    g_ctx->Unmap(g_white_tex, 0);
    return n;
}

static UINT g_probe_rows0, g_probe_rows1, g_probe_solid0, g_probe_solid1;
static ID3D11Texture2D* g_title;
static UINT g_title_w, g_title_h;
static DXGI_FORMAT g_title_fmt;
static LONG g_probe_ff_logged = -1;
static void probe_lobby(IDXGISwapChain* sc) {
    ID3D11Texture2D* back = nullptr;
    if (FAILED(sc->GetBuffer(0, __uuidof(ID3D11Texture2D), (void**)&back)) || !back) return;
    D3D11_TEXTURE2D_DESC bd;
    back->GetDesc(&bd);
    float W = (float)bd.Width, H = (float)bd.Height;                     // (ui_layout.h: MCC's fitted 16:9 page)
    ui_rect rows = mcc_probe_rows(W, H);
    UINT top = (UINT)rows.y0, bot = (UINT)rows.y1, h = bot - top;
    if (!g_probe || g_probe_h != h || g_probe_fmt != bd.Format) {
        if (g_probe) g_probe->Release();
        D3D11_TEXTURE2D_DESC sd{};
        sd.Width = 12; sd.Height = h; sd.MipLevels = 1; sd.ArraySize = 1; sd.Format = bd.Format;
        sd.SampleDesc.Count = 1; sd.Usage = D3D11_USAGE_STAGING; sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        g_probe = nullptr;
        g_dev->CreateTexture2D(&sd, nullptr, &g_probe);
        g_probe_h = h; g_probe_fmt = bd.Format;
    }
    bool ok = g_probe && bd.SampleDesc.Count == 1;
    for (int e = 0; e < 2 && ok; e++) {                   // OPTIONS' and START's left frame lines
        UINT x = (UINT)mcc_probe_x(W, H, e, g_ff_lobby != 0), left = x > 6 ? x - 6 : 0;   // (Firefight: its own row)
        if (left + 12 > bd.Width || bot > bd.Height) { ok = false; break; }
        D3D11_BOX box;                                     // field order is left, top, FRONT, right, bottom, back
        box.left = left; box.right = left + 12;
        box.top = top; box.bottom = bot;
        box.front = 0; box.back = 1;
        g_ctx->CopySubresourceRegion(g_probe, 0, 0, 0, 0, back, 0, &box);
        D3D11_MAPPED_SUBRESOURCE m;
        if (FAILED(g_ctx->Map(g_probe, 0, D3D11_MAP_READ, 0, &m))) { ok = false; break; }
        UINT rows = 0, solid = 0;
        for (UINT y = 0; y < h; y++) {
            const uint8_t* row = (const uint8_t*)m.pData + y * m.RowPitch;
            int on = 0;
            for (int xx = 0; xx < 12; xx++) on += frame_pixel(row + xx * 4, bd.Format);
            rows += on > 0;
            solid += on == 12;
        }
        g_ctx->Unmap(g_probe, 0);
        if (e == 0) g_probe_rows0 = rows; else g_probe_rows1 = rows;
        if (e == 0) g_probe_solid0 = solid; else g_probe_solid1 = solid;
        // a line down the tile height, not a blue band: the carnage report's blue team rows are blue straight across
        // (the tile showed over the scoreboard, live H2A Nov 6); in the lobby the strip is solid in 37% of rows at most
        // (its video behind the tiles; "a line only" made the tile blink there, s175-s176)
        // (upstream 0.3.0, build 20261113-1500) OPTIONS' strip is never filled in a lobby (0-11 solid rows of 192 in every
        // probe logged Nov 12-13), the carnage report's is; START's strip is filled now and then (95-192 solid) by the
        // lobby's video and focus, which took the panel away while the player cycled game types and edited options: only
        // its line is asked of it
        ok = rows > h * 7 / 10 && (e == 1 || solid < h * 6 / 10);
    }
    // Firefight's post-game report has the lobby's tile row (map, time, waves, difficulty, skull combo, and a 6th, TIME
    // MULTIPLIER, under the BOTS tile till s179) and opens no file on Back: its title tells them apart (ui_layout.h)
    UINT title = 0;
    if (ok && g_ff_lobby) {
        ui_rect tb = mcc_ff_title_probe(W, H);
        UINT tl = (UINT)tb.x0, tt = (UINT)tb.y0, tw = (UINT)(tb.x1 - tb.x0), th = (UINT)(tb.y1 - tb.y0);
        if (!g_title || g_title_w != tw || g_title_h != th || g_title_fmt != bd.Format) {
            if (g_title) g_title->Release();
            D3D11_TEXTURE2D_DESC sd{};
            sd.Width = tw; sd.Height = th; sd.MipLevels = 1; sd.ArraySize = 1; sd.Format = bd.Format;
            sd.SampleDesc.Count = 1; sd.Usage = D3D11_USAGE_STAGING; sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
            g_title = nullptr;
            g_dev->CreateTexture2D(&sd, nullptr, &g_title);
            g_title_w = tw; g_title_h = th; g_title_fmt = bd.Format;
        }
        D3D11_MAPPED_SUBRESOURCE m;
        D3D11_BOX box{tl, tt, 0, tl + tw, tt + th, 1};
        if (g_title && tl + tw <= bd.Width && tt + th <= bd.Height) {
            g_ctx->CopySubresourceRegion(g_title, 0, 0, 0, 0, back, 0, &box);
            if (SUCCEEDED(g_ctx->Map(g_title, 0, D3D11_MAP_READ, 0, &m))) {
                for (UINT y = 0; y < th; y++)
                    for (UINT x = 0; x < tw; x++) title += white_pixel((const uint8_t*)m.pData + y * m.RowPitch + x * 4, bd.Format);
                g_ctx->Unmap(g_title, 0);
            }
        }
        ok = title * 100 > tw * th * 3;                   // (letters: 9.6% of the box in the lobby, 0 after a match)
    }
    // (Nov 21, the owner: "When I move my mouse to low or over my game session the bots menu and reach menu can just
    // dissappear") MCC greys the top row's frames while its focus is on the maps or the session list, and the frames
    // read "not seen". The tiles stay while MCC's own lobby screen still runs (pg_lobby.cpp's hook of its Update) and its
    // title reads as it did when the frames were last seen (within a quarter): another screen over it (the carnage
    // report, Options & Career) or the match ends that
    static UINT title_sig;
    static bool held_logged;
    bool held = false;
    if (!g_ff_lobby) {
        ui_rect tb = mcc_lobby_title_probe(W, H);
        UINT letters = white_count(back, bd, tb);
        UINT area = (UINT)((tb.x1 - tb.x0) * (tb.y1 - tb.y0));
        if (ok) title_sig = letters;
        else if (g_lobby_visible && title_sig > area / 50 && pg_lobby_screen_live() &&
                 letters * 4 >= title_sig * 3 && letters * 4 <= title_sig * 5) {
            ok = true;
            held = true;
        }
        if (held != held_logged) {
            logf("lobby probe: %s (title %u letter pixels, %u when the frames were seen)",
                 held ? "top row greyed, the lobby kept" : "frames seen again or the lobby left", letters, title_sig);
            held_logged = held;
        }
    }
    back->Release();
    // (upstream 0.3.0, build 20261113-1500) the lobby's own video behind the strips (and a focused tile) made START's
    // strip "solid" in 100-190 of 192 rows now and then while the player cycled game types and maps, and the panel
    // vanished for a probe or two (live Nov 12-13: 0 to 192 solid on neighbouring probes, no screen change). A lobby is
    // only taken as gone after PROBE_MISSES misses in a row (a probe every 8 frames); it shows at the first hit.
    // (custom, Nov 24) the miss count is of the answer after our Nov 21 title hold above: a held lobby is a hit
    static bool raw_seen;
    static int misses;
    if (ok) misses = 0; else misses++;
    bool shown = ok || (g_lobby_visible && misses < PROBE_MISSES);
    if (ok != raw_seen || g_ff_lobby != g_probe_ff_logged) {      // (evidence: which row was read, what it found)
        raw_seen = ok;
        logf("lobby probe: %s lobby, %ux%u, OPTIONS %u (%u solid) START %u (%u solid) of %u rows, title %u -> %s",
             g_ff_lobby ? "Firefight" : "custom game", bd.Width, bd.Height, g_probe_rows0, g_probe_solid0, g_probe_rows1,
             g_probe_solid1, h, title, ok ? "on screen" : "not seen");
        g_probe_ff_logged = g_ff_lobby;
    }
    if (shown != g_lobby_visible)                      // (the panel's own state, with the numbers behind it)
        logf("lobby %s (OPTIONS %u rows %u solid, START %u rows %u solid, of %u)", shown ? "shown" : "hidden", g_probe_rows0,
             g_probe_solid0, g_probe_rows1, g_probe_solid1, h);
    g_lobby_visible = shown;
}

// (custom, Nov 11) Where MCC's MY GAME SESSION list stands: in the lobby's corner, the slide-out panel at the right edge
// (the cursor taken there) or moved to the middle (a player picked): the player's own box, always the list's first row,
// has a bright top edge along y 78-87 (1080 units) whose right end is the list's right edge (ui_layout.h
// mcc_session_row). Every 4th frame a strip of the back buffer across those rows: the longest run of light pixels
// (r, g, b over 140; the edge fades to the left, so its right end is the sure one), 120 units or longer, ending past
// x 600. g_sess_x1: that end in buffer px, 0 when not seen twice running (a moment's miss keeps the rows)
static ID3D11Texture2D* g_sess_tex;
static UINT g_sess_w, g_sess_h;
static DXGI_FORMAT g_sess_fmt;
static float g_sess_x1;
static int g_sess_miss;
static void probe_session(IDXGISwapChain* sc) {
    ID3D11Texture2D* back = nullptr;
    if (FAILED(sc->GetBuffer(0, __uuidof(ID3D11Texture2D), (void**)&back)) || !back) return;
    D3D11_TEXTURE2D_DESC bd;
    back->GetDesc(&bd);
    float H = (float)bd.Height, s = H / 1080.0f;
    UINT top = (UINT)mcc_session_probe_y0(H), bot = (UINT)mcc_session_probe_y1(H) + 1, h = bot - top;
    float found = 0;
    if (bd.SampleDesc.Count == 1 && bot <= bd.Height) {
        if (!g_sess_tex || g_sess_w != bd.Width || g_sess_h != h || g_sess_fmt != bd.Format) {
            if (g_sess_tex) g_sess_tex->Release();
            D3D11_TEXTURE2D_DESC sd{};
            sd.Width = bd.Width; sd.Height = h; sd.MipLevels = 1; sd.ArraySize = 1; sd.Format = bd.Format;
            sd.SampleDesc.Count = 1; sd.Usage = D3D11_USAGE_STAGING; sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
            g_sess_tex = nullptr;
            g_dev->CreateTexture2D(&sd, nullptr, &g_sess_tex);
            g_sess_w = bd.Width; g_sess_h = h; g_sess_fmt = bd.Format;
        }
        D3D11_MAPPED_SUBRESOURCE m;
        if (g_sess_tex) {
            D3D11_BOX box{ 0, top, 0, bd.Width, bot, 1 };
            g_ctx->CopySubresourceRegion(g_sess_tex, 0, 0, 0, 0, back, 0, &box);
            if (SUCCEEDED(g_ctx->Map(g_sess_tex, 0, D3D11_MAP_READ, 0, &m))) {
                UINT best = 0, best_end = 0;
                for (UINT y = 0; y < h; y++) {
                    const uint8_t* row = (const uint8_t*)m.pData + y * m.RowPitch;
                    UINT run = 0;
                    for (UINT x = 0; x < bd.Width; x++) {
                        int r, g, b;
                        const uint8_t* p = row + x * 4;
                        if (bd.Format == DXGI_FORMAT_B8G8R8A8_UNORM || bd.Format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB) { b = p[0]; g = p[1]; r = p[2]; }
                        else if (bd.Format == DXGI_FORMAT_R10G10B10A2_UNORM) {
                            uint32_t v = *(const uint32_t*)p; r = (v & 1023) >> 2; g = ((v >> 10) & 1023) >> 2; b = ((v >> 20) & 1023) >> 2;
                        } else { r = p[0]; g = p[1]; b = p[2]; }
                        if (r > 140 && g > 140 && b > 140) {
                            if (++run > best) { best = run; best_end = x; }
                        } else run = 0;
                    }
                }
                g_ctx->Unmap(g_sess_tex, 0);
                if (best >= 120 * s && best_end > 600 * s) found = (float)best_end + 1;
            }
        }
    }
    back->Release();
    if (found > 0) { g_sess_x1 = found; g_sess_miss = 0; }
    else if (++g_sess_miss >= 2) g_sess_x1 = 0;
}

static bool in_ce_menus() {
    __try {
        return bots_title(g_session) && g_lobby_visible && g_exe[0x4000B8C + 0x11] == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}

static const char* DIFF_NAME[HB_TIERS + 1] = { "Easy", "Normal", "Heroic", "Legendary", "Scaling", "Demon", "Blind",
                                               "Tactician", "Mythic", "Noble", "Experimental", "Mixed" };   // (bots_panel.cpp tiers, then Mixed)

// MCC lays its menus out on the back buffer; the window shows that buffer stretched to its client area. The two differ
// when the window was moved or resized without MCC resizing its buffer (a borderless window put on another monitor):
// MCC's menus are placed by the buffer's size, so ours are too, then mapped into the window ImGui draws and clicks in
// (io.DisplayFramebufferScale makes ImGui render window units onto the whole buffer).
static float g_bb_w, g_bb_h;              // the back buffer, every frame (h_present)
static ImVec2 bb_size() {
    ImVec2 d = ImGui::GetIO().DisplaySize;
    return g_bb_w > 0 && g_bb_h > 0 ? ImVec2(g_bb_w, g_bb_h) : d;
}
static ImVec4 to_ui(ui_rect r) {          // back buffer px -> window px
    ImVec2 d = ImGui::GetIO().DisplaySize, b = bb_size();
    float kx = d.x / b.x, ky = d.y / b.y;
    return ImVec4(r.x0 * kx, r.y0 * ky, r.x1 * kx, r.y1 * ky);
}
// our windows' scale: MCC's menu page fitted into the window (ui_layout.h mcc_content), in window px
static float ui_scale() { ImVec2 d = ImGui::GetIO().DisplaySize; return mcc_content(d.x, d.y).s; }

// --- the tile: same size as the lobby's tiles, the next slot right of START (ui_layout.h bots_tile_rect)
static ImVec4 tile_rect() {
    ImVec2 b = bb_size();
    return to_ui(bots_tile_rect(b.x, b.y, g_ff_lobby != 0));
}

static ImFont* g_font_label;   // Bahnschrift (Windows), close to MCC's condensed UI font
static ImFont* g_font_small;

static void draw_helmet(ImDrawList* dl, ImVec2 c, float r, float t, ImU32 line) {
    // Spartan helmet in the stock tiles' style: thin light-blue line art, no fill. Dome, cheek
    // guards, wide visor with a glint; an active-camo shimmer drifts through it.
    float w = r * 0.075f;
    dl->PathArcTo(ImVec2(c.x, c.y - r * 0.05f), r * 0.80f, 3.25f, 6.17f, 36);
    dl->PathStroke(line, 0, w);
    ImVec2 shell[7] = { {c.x - r * 0.79f, c.y + r * 0.02f}, {c.x - r * 0.74f, c.y + r * 0.55f}, {c.x - r * 0.32f, c.y + r * 0.86f},
                        {c.x, c.y + r * 0.92f}, {c.x + r * 0.32f, c.y + r * 0.86f}, {c.x + r * 0.74f, c.y + r * 0.55f},
                        {c.x + r * 0.79f, c.y + r * 0.02f} };
    dl->AddPolyline(shell, 7, line, 0, w);
    ImVec2 visor[6] = { {c.x - r * 0.64f, c.y - r * 0.16f}, {c.x + r * 0.64f, c.y - r * 0.16f}, {c.x + r * 0.56f, c.y + r * 0.22f},
                        {c.x + r * 0.16f, c.y + r * 0.38f}, {c.x - r * 0.16f, c.y + r * 0.38f}, {c.x - r * 0.56f, c.y + r * 0.22f} };
    dl->AddConvexPolyFilled(visor, 6, IM_COL32(110, 185, 235, 40));
    dl->AddPolyline(visor, 6, line, ImDrawFlags_Closed, w);
    dl->AddLine(ImVec2(c.x - r * 0.48f, c.y - r * 0.04f), ImVec2(c.x - r * 0.12f, c.y - r * 0.04f), line, w * 0.8f);
    dl->AddLine(ImVec2(c.x - r * 0.42f, c.y + r * 0.62f), ImVec2(c.x - r * 0.18f, c.y + r * 0.74f), line, w * 0.7f);
    dl->AddLine(ImVec2(c.x + r * 0.42f, c.y + r * 0.62f), ImVec2(c.x + r * 0.18f, c.y + r * 0.74f), line, w * 0.7f);
    // active camo: faint refractive ripples sweeping down through the helmet
    for (int k = 0; k < 4; k++) {
        float ph = fmodf(t * 0.45f + k * 0.25f, 1.0f), y = c.y - r * 0.8f + ph * r * 1.7f;
        float a = sinf(ph * 3.14159f) * 0.45f, wob = sinf(t * 3.0f + k) * r * 0.10f;
        dl->AddBezierCubic(ImVec2(c.x - r * 0.78f, y), ImVec2(c.x - r * 0.26f, y - wob), ImVec2(c.x + r * 0.26f, y + wob),
                           ImVec2(c.x + r * 0.78f, y), IM_COL32(190, 235, 255, (int)(a * 255)), w * 0.6f);
    }
}

static void draw_tile(float t) {
    ImGuiIO& io = ImGui::GetIO();
    ImVec4 r = tile_rect();
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    ImVec2 a(r.x, r.y), b(r.z, r.w);
    ImVec2 m = io.MousePos;
    g_hover_tile = m.x >= a.x && m.x <= b.x && m.y >= a.y && m.y <= b.y;
    float h = b.y - a.y, w = b.x - a.x;
    // colours sampled from the stock tiles (START): frame, label, icon line, highlight bar
    const ImU32 frame = g_hover_tile ? IM_COL32(150, 215, 250, 255) : IM_COL32(78, 132, 168, 230);
    const ImU32 label = IM_COL32(112, 178, 222, 255), icon = g_hover_tile ? IM_COL32(150, 215, 250, 255) : IM_COL32(96, 168, 220, 255);
    dl->AddRectFilled(a, b, g_hover_tile ? IM_COL32(24, 44, 62, 225) : IM_COL32(14, 26, 38, 200));
    dl->AddRect(a, b, frame, 0, 0, g_hover_tile ? 2.5f : 1.2f);
    dl->AddRectFilled(ImVec2(a.x, b.y + h * 0.035f), ImVec2(b.x, b.y + h * 0.065f),
                      g_hover_tile ? IM_COL32(120, 205, 250, 255) : IM_COL32(70, 120, 150, 200));   // highlight bar
    draw_helmet(dl, ImVec2(a.x + w * 0.5f, a.y + h * 0.40f), h * 0.27f, t, icon);
    float fs = h * 0.115f;
    dl->AddRectFilled(ImVec2(a.x + 1, b.y - fs * 1.45f), ImVec2(b.x - 1, b.y - 1), IM_COL32(4, 8, 12, 200));
    dl->AddText(g_font_label, fs, ImVec2(a.x + fs * 0.35f, b.y - fs * 1.25f), label, "BOTS");
    char sum[64];
    if (g_shm->bots_enabled && g_shm->lidar_mode)
        sprintf_s(sum, "LiDAR %u", g_shm->lidar_players);
    else if (g_shm->bots_enabled)
    {
        // the list in a few words: 7v8 Legendary, 12 bots Mixed (more than two teams), No bots
        const hb_roster& R = g_ff_lobby ? hb_ff_list() : g_roster;   // (Firefight: its own list)
        int teams = 0, tier = -1, n = R.n;
        for (int t = 0; t < HB_TEAMS_MAX; t++) teams += roster_on_team(R, t) > 0;
        for (int i = 0; i < n; i++) tier = tier < 0 || tier == R.bot[i].tier ? R.bot[i].tier : HB_TIERS;
        const char* d = tier < 0 ? "" : DIFF_NAME[tier < HB_TIERS ? tier : HB_TIERS];
        if (!n) sprintf_s(sum, "No bots");
        else if (g_ff_lobby) sprintf_s(sum, "%d %s %s", n, n == 1 ? "bot" : "bots", d);
        else if (teams <= 2) sprintf_s(sum, "%dv%d %s", roster_on_team(R, 0), roster_on_team(R, 1), d);
        else sprintf_s(sum, "%d bots %s", R.n, d);
    }
    else
        sprintf_s(sum, "OFF");
    float ss = fs * 0.78f;
    ImVec2 ts = g_font_label->CalcTextSizeA(ss, 1e9f, 0, sum);
    dl->AddText(g_font_label, ss, ImVec2(b.x - ts.x - fs * 0.35f, b.y - fs * 1.12f), IM_COL32(150, 195, 222, 230), sum);
    // key prompt under the tile, like MCC's button prompts: [B] Bots (hidden under the open panel)
    float ks = fs * 0.85f, ky = b.y + h * 0.10f;
    if (!g_panel) {                                          // (the device used last: its buttons, both sticks on a pad)
        const char* key = g_pad_last ? "LS+RS" : "B";
        float kw = g_font_label->CalcTextSizeA(ks, 1e9f, 0, key).x + ks * 0.66f;
        dl->AddRect(ImVec2(a.x, ky), ImVec2(a.x + kw, ky + ks * 1.2f), IM_COL32(170, 200, 215, 220), 2.0f, 0, 1.2f);
        dl->AddText(g_font_label, ks, ImVec2(a.x + ks * 0.33f, ky + ks * 0.1f), IM_COL32(200, 220, 230, 240), key);
        dl->AddText(g_font_label, ks, ImVec2(a.x + kw + ks * 0.4f, ky + ks * 0.1f), IM_COL32(170, 200, 215, 230), "Bots");
    }
    if (g_hover_tile && ImGui::IsMouseClicked(0)) g_panel = true;
}

// (custom, Nov 16) Project Noble (proving_grounds.cpp): its tile in Halo: Reach's custom game lobby, the slot right
// of BOTS, drawn as the stock tiles are; a click or P opens it
static void play_sound(int kind, uint32_t volume);
static bool g_hover_pg;                  // the mouse is on the PROJECT NOBLE tile (its clicks are ours)
static volatile bool g_pg_open_req;      // P pressed (wndproc): opened on the next frame
// (Nov 23, the owner, after his friend's mod: "access his mod from any menu at anytime with a controller keybind ... Badge
// and buttons") LB + RB in any of MCC's menus (not a match) opens Project Noble at once, over whatever MCC shows; a
// small badge at the top left of MCC's menus names the buttons and opens it too when clicked. (Nov 23, the owner: "Use
// my left and right bumpers instead of triggers. the triggers interact with the main menu": LT + RT before)
static bool g_menus_now;                  // MCC's menus are up (no match, no film): the badge and the buttons count
static bool g_pg_anywhere;                // Project Noble opened away from Halo: Reach's lobby, drawn where it was opened
// (Nov 23, the owner: the walk to the Theater "takes quite a while") the launcher opened Project Noble at MCC's main menu
// and it has been up since (MCC's pad held back, no match): MCC is still on its main menu's top item, so a menu route
// needs no B and Up first
static volatile bool g_mcc_untouched;
static volatile LONG g_badge_x0, g_badge_y0, g_badge_x1, g_badge_y1;   // the badge, window px (0 wide: not drawn)
static void draw_pg_badge() {
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    float s = ImGui::GetIO().DisplaySize.y / 1080.0f;
    if (s <= 0) return;
    ImFont* f = g_font_small;
    float fs = 16 * s;
    const char* name = "PROJECT NOBLE";
    ImVec2 ts = f->CalcTextSizeA(fs, 1e9f, 0, name);
    float x0 = 4 * s, y0 = 4 * s, pad = 9 * s, g = 20 * s;          // (two glyphs, LT RT, after the name)
    float x1 = x0 + pad + ts.x + 10 * s + 2 * g + 6 * s + pad, y1 = y0 + 30 * s;
    ImVec2 m = ImGui::GetIO().MousePos;
    bool hov = m.x >= x0 && m.x <= x1 && m.y >= y0 && m.y <= y1;
    dl->AddRectFilled(ImVec2(x0, y0), ImVec2(x1, y1), hov ? IM_COL32(40, 60, 80, 230) : IM_COL32(12, 18, 26, 200), 3 * s);
    dl->AddRect(ImVec2(x0, y0), ImVec2(x1, y1), IM_COL32(170, 190, 210, hov ? 220 : 140), 3 * s, 0, 1.2f * s);
    dl->AddText(f, fs, ImVec2(x0 + pad, y0 + (y1 - y0 - ts.y) * 0.5f), IM_COL32(222, 228, 234, 255), name);
    float gx = x0 + pad + ts.x + 10 * s;
    for (int k = 0; k < 2; k++) {                                       // (the triggers, drawn: a rounded tab, LT / RT)
        float a = gx + k * (g + 6 * s);
        dl->AddRect(ImVec2(a, y0 + 6 * s), ImVec2(a + g, y1 - 6 * s), IM_COL32(200, 210, 220, 220), 4 * s, 0, 1.2f * s);
        const char* l = k ? "RB" : "LB";
        ImVec2 ls = f->CalcTextSizeA(11 * s, 1e9f, 0, l);
        dl->AddText(f, 11 * s, ImVec2(a + (g - ls.x) * 0.5f, y0 + (y1 - y0 - ls.y) * 0.5f), IM_COL32(222, 228, 234, 255), l);
    }
    g_badge_x0 = (LONG)x0; g_badge_y0 = (LONG)y0; g_badge_x1 = (LONG)x1; g_badge_y1 = (LONG)y1;
}
static bool reach_lobby() { return g_session == 5 && !g_ff_lobby; }
static void draw_pg_tile(float t) {
    ImGuiIO& io = ImGui::GetIO();
    ImVec2 bb = bb_size();
    ImVec4 r = to_ui(pg_tile_rect(bb.x, bb.y));
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    ImVec2 a(r.x, r.y), b(r.z, r.w), m = io.MousePos;
    g_hover_pg = m.x >= a.x && m.x <= b.x && m.y >= a.y && m.y <= b.y;
    float h = b.y - a.y, w = b.x - a.x;
    const ImU32 frame = g_hover_pg ? IM_COL32(150, 215, 250, 255) : IM_COL32(78, 132, 168, 230);
    const ImU32 icon = g_hover_pg ? IM_COL32(150, 215, 250, 255) : IM_COL32(96, 168, 220, 255);
    dl->AddRectFilled(a, b, g_hover_pg ? IM_COL32(24, 44, 62, 225) : IM_COL32(14, 26, 38, 200));
    dl->AddRect(a, b, frame, 0, 0, g_hover_pg ? 2.5f : 1.2f);
    dl->AddRectFilled(ImVec2(a.x, b.y + h * 0.035f), ImVec2(b.x, b.y + h * 0.065f),
                      g_hover_pg ? IM_COL32(120, 205, 250, 255) : IM_COL32(70, 120, 150, 200));
    // our own mark: a ring, a chevron over a bar (no game art), a slow pulse
    ImVec2 c(a.x + w * 0.5f, a.y + h * 0.40f);
    float rr = h * 0.25f, pulse = 0.5f + 0.5f * sinf(t * 2.0f);
    dl->AddCircle(c, rr, icon, 40, h * 0.02f);
    dl->AddCircle(c, rr * (1.08f + 0.06f * pulse), IM_COL32(150, 215, 250, (int)(60 * pulse)), 40, h * 0.012f);
    ImVec2 chev[3] = { ImVec2(c.x - rr * 0.55f, c.y + rr * 0.05f), ImVec2(c.x, c.y - rr * 0.5f), ImVec2(c.x + rr * 0.55f, c.y + rr * 0.05f) };
    dl->AddPolyline(chev, 3, icon, 0, h * 0.03f);
    dl->AddLine(ImVec2(c.x - rr * 0.45f, c.y + rr * 0.38f), ImVec2(c.x + rr * 0.45f, c.y + rr * 0.38f), icon, h * 0.025f);
    float fs = h * 0.105f;
    dl->AddRectFilled(ImVec2(a.x + 1, b.y - fs * 1.55f), ImVec2(b.x - 1, b.y - 1), IM_COL32(4, 8, 12, 200));
    dl->AddText(g_font_label, fs, ImVec2(a.x + fs * 0.35f, b.y - fs * 1.35f), IM_COL32(112, 178, 222, 255), "PROJECT NOBLE");
    float ks = h * 0.115f * 0.85f, ky = b.y + h * 0.10f;
    {                                                        // (Nov 19: the pad's too, both triggers: pad_frame)
        const char* key = g_pad_last ? "LB+RB" : "P";
        float kw = g_font_label->CalcTextSizeA(ks, 1e9f, 0, key).x + ks * 0.66f;
        dl->AddRect(ImVec2(a.x, ky), ImVec2(a.x + kw, ky + ks * 1.2f), IM_COL32(170, 200, 215, 220), 2.0f, 0, 1.2f);
        dl->AddText(g_font_label, ks, ImVec2(a.x + ks * 0.33f, ky + ks * 0.1f), IM_COL32(200, 220, 230, 240), key);
        dl->AddText(g_font_label, ks, ImVec2(a.x + kw + ks * 0.4f, ky + ks * 0.1f), IM_COL32(170, 200, 215, 230), "Matchmaking");
    }
    if (g_hover_pg && ImGui::IsMouseClicked(0)) { pg_open(); play_sound(PS_OPEN, g_sounds); }
}

static unsigned long long make_texture(int w, int h, const unsigned char* rgba);

// (custom, Nov 11) the lobby's bots as players in MCC's "MY GAME SESSION" list, under the player's own row (always the
// first: the host's), as MCC draws a player: the team's colour bar, a box in the team's colour, the emblem, the clan tag
// ("[ ]" with none, as MCC shows it) over the name; and the session's count in the header (8/16). The owner: "I would
// like them to show as a 'real player' In my lobbys game session under my name which is always the top one". Drawn by
// the mod (ui_layout.h mcc_session_row): MCC's own session holds only the player, the bots join as the match loads.
// While the lobby's tile row is on screen and the panel is shut; the rows fade in one after another when the lineup
// changes (Bot Matchmaking seating the next bots), a lobby filling
static ImU32 faded(ImU32 c, float a) {
    return (c & 0x00FFFFFFu) | ((ImU32)(((c >> 24) & 255) * (a < 0 ? 0 : a > 1 ? 1 : a)) << 24);
}
static void play_sound(int kind, uint32_t volume);
extern uint32_t g_sounds;
// (custom, Nov 11) the bots' rows can be picked, as MCC's players can: a click opens the bot's menu (draw_bot_menu, MCC's
// right-hand player menu: PLAYER DETAILS, SWAP FOR NEXT BOT, BACK), PLAYER DETAILS its card (bots_panel.cpp bot_card).
// The mouse's: MCC's own pad and keys move through its list, which does not hold the bots. While a menu or card is open
// MCC gets no input and its cursor stays put (wndproc, h_present), Esc closes it
static int g_sess_hover = -1;          // the bot row under the mouse this frame (its clicks are ours: wndproc)
static volatile bool g_sess_drawn;     // rows drawn last frame: the mouse goes to our frame (wndproc)
static int g_bot_menu = -1;            // the bot whose menu is open (its seat), -1 none
static bool g_bot_card;                // its Player Details card is open
static hb_bot g_menu_bot;              // that bot as it was picked (the list may change under it)
static int g_menu_frame = -1;          // the frame it opened on: that click is not the menu's too
static bool bot_ui() { return g_bot_menu >= 0 || g_bot_card; }
static void draw_session(float t) {
    if (!g_shm || !g_shm->bots_enabled || g_shm->lidar_mode || g_sess_x1 <= 0) return;
    const hb_roster& R = g_ff_lobby ? hb_ff_list() : g_roster;
    if (!R.n) return;
    g_sess_hover = -1;
    ImVec2 mouse = ImGui::GetIO().MousePos;
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    ImVec2 bb = bb_size();
    static uint32_t sig_was = 0;
    static float joined_at = -10.0f;
    uint32_t sig = 2166136261u;                                // the lineup: names and teams
    for (int i = 0; i < R.n; i++) {
        for (const char* c = R.bot[i].name; *c; c++) sig = (sig ^ (uint8_t)*c) * 16777619u;
        sig = (sig ^ R.bot[i].team) * 16777619u;
    }
    if (sig != sig_was) { sig_was = sig; joined_at = t; }
    float x1 = g_sess_x1;                                      // (probe_session: the player's box's right edge)
    ImVec4 hr = to_ui(mcc_session_header(bb.y, x1));
    float s = (hr.w - hr.y) / 36.0f;                           // px per 1080 unit (the header bar: 36 units)
    char cnt[16];
    sprintf_s(cnt, "%d/%d", R.n + 1, g_ff_lobby ? ff_players() : 16);   // (Nov 24: Reach Firefight /8, ODST /4)
    float cs = 19.0f * s;
    ImVec2 ct = g_font_label->CalcTextSizeA(cs, 1e9f, 0, cnt);
    dl->AddText(g_font_label, cs, ImVec2(hr.z - ct.x - 12 * s, (hr.y + hr.w - ct.y) * 0.5f), IM_COL32(205, 222, 235, 235), cnt);
    for (int k = 0; k < R.n; k++) {
        const hb_bot& b = R.bot[k];
        float a = (t - joined_at) * 3.0f - k * 0.12f;          // (one after another, a third of a second each)
        if (a <= 0) continue;
        ImVec4 r = to_ui(mcc_session_row(bb.y, x1, k + 1));
        float bx = mcc_session_bar_x(bb.y, x1);
        ImVec4 bar = to_ui(ui_rect{ bx, 0, bx + 12 * (bb.y / 1080.0f), 0 });
        float u = (r.w - r.y) / 44.0f;                         // px per unit in this row
        ImU32 tc = team_colour(b.team);
        int tr = tc & 255, tg = (tc >> 8) & 255, tb = (tc >> 16) & 255;
        ImU32 fill_l = IM_COL32(tr * 55 / 100, tg * 55 / 100, tb * 55 / 100, 235);
        ImU32 fill_r = IM_COL32(tr * 30 / 100, tg * 30 / 100, tb * 30 / 100, 225);
        ImU32 edge = IM_COL32(tr * 85 / 100 + 30, tg * 85 / 100 + 30, tb * 85 / 100 + 30, 200);
        bool hov = !bot_ui() && a >= 1.0f && mouse.x >= bar.x && mouse.x <= r.z && mouse.y >= r.y && mouse.y <= r.w;
        if (hov) {                                             // (MCC's focus: a lighter box, a white frame)
            g_sess_hover = k;
            fill_l = IM_COL32(tr * 75 / 100 + 20, tg * 75 / 100 + 20, tb * 75 / 100 + 20, 245);
            fill_r = IM_COL32(tr * 45 / 100 + 10, tg * 45 / 100 + 10, tb * 45 / 100 + 10, 240);
            edge = IM_COL32(235, 245, 250, 255);
        }
        dl->AddRectFilled(ImVec2(bar.x, r.y), ImVec2(bar.z, r.w), faded(tc, a));
        // (custom, Nov 11) its rank badge left of the bar, where MCC puts the player's: a tour's shield and the level's
        // insignia, by its difficulty (bots_panel.cpp bot_rank)
        int rtour, rlevel;
        bot_rank(b.name, b.tier, &rtour, &rlevel);
        rank_badge(dl, ImVec2(r.x - 38 * u, (r.y + r.w) * 0.5f), 46 * u, rtour, rlevel, a);
        // (custom, Nov 11) its nameplate, MCC's own card, as MCC draws a player (the plain ones in the team's colour);
        // the team's shade where none is to be had
        int np = bot_nameplate(b.name);
        unsigned long long npt = np > 0 ? nameplate_tex(np, make_texture) : 0;
        if (npt) {
            ImU32 tint = nameplate_team(np) ? IM_COL32(tr * 70 / 100 + 76, tg * 70 / 100 + 76, tb * 70 / 100 + 76, 255)
                                            : IM_COL32(255, 255, 255, 255);
            dl->AddImage((ImTextureID)npt, ImVec2(r.x, r.y), ImVec2(r.z, r.w), ImVec2(0, 0), ImVec2(1, 1), faded(tint, a));
            if (hov) dl->AddRectFilled(ImVec2(r.x, r.y), ImVec2(r.z, r.w), faded(IM_COL32(255, 255, 255, 34), a));
        } else {
            dl->AddRectFilledMultiColor(ImVec2(r.x, r.y), ImVec2(r.z, r.w), faded(fill_l, a), faded(fill_r, a),
                                        faded(fill_r, a), faded(fill_l, a));
        }
        dl->AddRect(ImVec2(r.x, r.y), ImVec2(r.z, r.w), faded(npt && !hov ? IM_COL32(0, 0, 0, 150) : edge, a), 0, 0,
                    hov ? 2.0f * u : 1.0f);
        // the emblem (brain/emblems.py: the one MCC shows for it in the games), else a plain badge
        ImVec2 e0(r.x + 9 * u, r.y + 6 * u), e1(r.x + 41 * u, r.y + 38 * u);
        unsigned long long em = bot_emblem(b.name, make_texture);
        if (em) dl->AddImage((ImTextureID)em, e0, e1, ImVec2(0, 0), ImVec2(1, 1), faded(IM_COL32(255, 255, 255, 255), a));
        else {
            dl->AddRectFilled(e0, e1, faded(IM_COL32(20, 28, 36, 220), a));
            dl->AddRect(e0, e1, faded(edge, a), 0, 0, 1.0f);
        }
        const char* clan = profile_clan_of(b.name);
        char tag[12];
        sprintf_s(tag, clan[0] ? "[%s]" : "[ ]", clan);
        float x = r.x + 55 * u;
        ImU32 shade = faded(IM_COL32(0, 0, 0, 170), a);           // (a dark edge under the words: light nameplates)
        dl->AddText(g_font_label, 15 * u, ImVec2(x + u, r.y + 5 * u), shade, tag);
        dl->AddText(g_font_label, 21 * u, ImVec2(x + u, r.y + 20 * u), shade, b.name);
        dl->AddText(g_font_label, 15 * u, ImVec2(x, r.y + 4 * u), faded(IM_COL32(222, 228, 234, 235), a), tag);
        dl->AddText(g_font_label, 21 * u, ImVec2(x, r.y + 19 * u), faded(IM_COL32(255, 255, 255, 255), a), b.name);
    }
    if (g_sess_hover >= 0 && ImGui::IsMouseClicked(0)) {       // a bot picked: its menu
        g_bot_menu = g_sess_hover;
        g_menu_bot = R.bot[g_sess_hover];
        g_menu_frame = ImGui::GetFrameCount();
        play_sound(PS_SELECT, g_sounds);
    }
}

// (custom, Nov 11) the bot's menu: MCC's player menu, a panel down the right side (measured from the owner's screenshot
// with his own name picked: its edge 588 units in from the frame's right, his name at 545 in, the options' bars 545-82
// in, 55 high, 60 apart from y 115), the bot's name, what it plays as, and its options. A click off it, Esc or the
// pad's B closes it
static void draw_bot_menu() {
    ImVec2 bb = bb_size();
    ui_page f = mcc_frame(bb.x, bb.y);
    float right = f.x0 + f.w;
    auto P = [&](float in, float y) {                          // units in from the frame's right, down from the top
        ImVec4 v = to_ui(ui_rect{ right - in * f.s, y * f.s, right - in * f.s, y * f.s });
        return ImVec2(v.x, v.y);
    };
    ImVec2 d = ImGui::GetIO().DisplaySize, m = ImGui::GetIO().MousePos;
    float u = P(0, 1).y - P(0, 0).y;                           // px per unit
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    ImVec2 p0 = P(588, 0);
    dl->AddRectFilled(p0, ImVec2(d.x, d.y), IM_COL32(10, 22, 33, 240));
    dl->AddRectFilledMultiColor(p0, ImVec2(d.x, d.y), IM_COL32(26, 48, 66, 120), IM_COL32(10, 22, 33, 0),
                                IM_COL32(10, 22, 33, 0), IM_COL32(26, 48, 66, 120));
    dl->AddRectFilled(p0, ImVec2(p0.x + 2.5f * u, d.y), IM_COL32(96, 170, 220, 230));   // its lit left edge
    const hb_bot& b = g_menu_bot;
    const char* clan = profile_clan_of(b.name);
    char title[32];
    sprintf_s(title, clan[0] ? "[%s] %s" : "%s%s", clan, b.name);
    dl->AddText(g_font_label, 27 * u, P(545, 38), IM_COL32(245, 248, 250, 255), title);
    char sub[48];
    sprintf_s(sub, "%s bot  -  %s", tier_name(b.tier), g_ff_lobby ? "your team" : team_name(b.team));
    dl->AddText(g_font_label, 17 * u, P(545, 74), IM_COL32(150, 190, 215, 230), sub);
    const char* items[3];
    int n = 0, act[3];
    items[n] = "PLAYER DETAILS"; act[n++] = 0;
    if (hb_matchmaking && !g_ff_lobby) { items[n] = "SWAP FOR NEXT BOT"; act[n++] = 1; }
    items[n] = "BACK"; act[n++] = 2;
    int hit = -1;
    for (int k = 0; k < n; k++) {
        ImVec2 a = P(545, 115 + 60.0f * k), z = P(82, 170 + 60.0f * k);
        bool hov = m.x >= a.x && m.x <= z.x && m.y >= a.y && m.y <= z.y;
        if (hov) hit = act[k];
        dl->AddRectFilled(a, z, hov ? IM_COL32(44, 86, 120, 240) : IM_COL32(22, 40, 57, 215));
        if (hov) dl->AddRectFilled(a, ImVec2(a.x + 3 * u, z.y), IM_COL32(150, 215, 250, 255));
        dl->AddText(g_font_label, 19 * u, ImVec2(a.x + 15 * u, (a.y + z.y) * 0.5f - 10 * u),
                    hov ? IM_COL32(220, 240, 252, 255) : IM_COL32(140, 196, 232, 255), items[k]);
    }
    bool click = ImGui::IsMouseClicked(0) && ImGui::GetFrameCount() != g_menu_frame;
    if (click && hit == 0) { g_bot_card = true; play_sound(PS_SELECT, g_sounds); }
    else if (click && hit == 1) {                              // (Bot Matchmaking: the next pool bot takes this seat)
        for (int i = 0; i < g_roster.n; i++)
            if (!_stricmp(g_roster.bot[i].name, b.name)) {
                if (bot_pool_swap(g_roster, i, g_shm->difficulty)) { g_shm->settings_seq++; save_settings(); }
                break;
            }
        g_bot_menu = -1;
        play_sound(PS_SELECT, g_sounds);
    } else if ((click && (hit == 2 || m.x < p0.x)) || ImGui::IsKeyPressed(ImGuiKey_GamepadFaceRight, false)) {
        g_bot_menu = -1;
        play_sound(PS_BACK, g_sounds);
    }
}

// a texture from RGBA pixels for the profile view's pictures (game logos, bot looks), on MCC's own device
static unsigned long long make_texture(int w, int h, const unsigned char* rgba) {
    if (!g_dev) return 0;
    D3D11_TEXTURE2D_DESC d{};
    d.Width = w; d.Height = h; d.MipLevels = 1; d.ArraySize = 1; d.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    d.SampleDesc.Count = 1; d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    D3D11_SUBRESOURCE_DATA sd{ rgba, (UINT)w * 4, 0 };
    ID3D11Texture2D* t = nullptr;
    ID3D11ShaderResourceView* v = nullptr;
    if (FAILED(g_dev->CreateTexture2D(&d, &sd, &t))) return 0;
    g_dev->CreateShaderResourceView(t, nullptr, &v);
    t->Release();
    return (unsigned long long)(intptr_t)v;
}

// the profile view's 3D bot (model_view.cpp) on MCC's device, the game's state kept around it
static unsigned long long render_model(const wchar_t* path, const mv_pick* picks, int n, const mv_colors& c, float yaw,
                                       int w, int h) {
    return mv_render(g_dev, g_ctx, path, picks, n, c, yaw, w, h);
}
static bool model_has(const wchar_t* path, const char* region, const char* perm) { return mv_has(g_dev, path, region, perm); }

// The BOTS panel's sounds (bots_panel.cpp panel_sound_wav makes them): played from memory (PlaySound, async: one at
// a time, the next cuts the last short), made again when the volume changes (playback stopped first: it reads them)
static void play_sound(int kind, uint32_t volume) {
    static char wav[5][12000];
    static uint32_t made[5] = { 999, 999, 999, 999, 999 };
    if (kind < PS_MOVE || kind > PS_ERROR || !volume) return;
    if (made[kind] != volume) {
        PlaySoundW(nullptr, nullptr, 0);
        if (!panel_sound_wav(kind, volume, wav[kind], (int)sizeof wav[kind])) return;
        made[kind] = volume;
    }
    PlaySoundW((LPCWSTR)wav[kind], nullptr, SND_MEMORY | SND_ASYNC | SND_NODEFAULT);
}

static void panel_env(bots_panel_env& e) {
    e.make_texture = make_texture;
    e.render_model = render_model; e.model_has = model_has; e.model_zoom = mv_set_zoom; e.model_head = mv_head; e.model_headroom = mv_set_headroom;
    e.roster = g_ff_lobby ? &hb_ff_list() : &g_roster;    // (Firefight: its own list; the 16-player list is kept)
    e.enabled = &g_shm->bots_enabled; e.difficulty = &g_shm->difficulty;
    e.lidar_mode = &g_shm->lidar_mode; e.lidar_players = &g_shm->lidar_players;
    e.collector = &g_collector;
    e.sounds = &g_sounds; e.play_sound = play_sound; e.scale_games = &g_scale_games;
    e.matchmaking = &hb_matchmaking;
    e.pad = g_pad_last;
    e.title = (int)g_session; e.scale = ui_scale();
    e.f_title = e.f_head = e.f_body = e.f_small = g_font_small;
    e.open = &g_panel;
}
// (custom, Nov 17) a bot's Reach figure for Project Noble's player card (bots_panel.cpp bot_figure, on MCC's device)
static unsigned long long pg_figure(const char* name, bool bot, float yaw, int w, int h) {
    bots_panel_env e{};
    panel_env(e);
    return bot ? bot_figure(e, name, yaw, w, h) : person_figure(e, name, yaw, w, h);
}
// (custom, Nov 16) what Project Noble's screens work with
static void pg_env_fill(pg_env& e, bool lobby_visible) {
    e.roster = &g_roster;
    e.difficulty = g_shm->difficulty;
    e.scale = ui_scale();
    ImVec2 d = ImGui::GetIO().DisplaySize;
    e.W = d.x; e.H = d.y;
    e.f_label = g_font_label; e.f_small = g_font_small;
    e.make_texture = make_texture;
    e.play_sound = play_sound; e.sounds = g_sounds;
    e.pad = g_pad_last;
    e.lobby_visible = lobby_visible;
    e.in_game = mcc_menu_state() == 1;
    e.bots_enabled = &g_shm->bots_enabled; e.lidar_mode = &g_shm->lidar_mode;
    e.figure = pg_figure;
}

static void draw_panel() {
    // the BOTS panel (bots_panel.cpp): the exact bots of the next match, saved in botcore.ini
    bots_panel_env e{};
    panel_env(e);
    if (bots_panel(e)) { g_shm->settings_seq++; save_settings(); }
}
// (custom, Nov 11) a picked bot's Player Details card (bots_panel.cpp bot_card): closed, the menu goes with it
static void draw_card() {
    bots_panel_env e{};
    panel_env(e);
    if (!bot_card(e, g_menu_bot)) { g_bot_card = false; g_bot_menu = -1; play_sound(PS_BACK, g_sounds); }
}

// (custom, Nov 10) Bot Matchmaking: after a match with bots (botcore.cpp g_pool_due), the next pool bots take the main
// list's seats, here on the thread that draws and edits the list. Not after Firefight (its own 3-bot list), not in
// LiDAR mode, not with bots off
extern volatile LONG g_pool_due;
static void pool_after_match() {
    if (!InterlockedExchange(&g_pool_due, 0)) return;
    // (custom, Nov 16) a Project Noble session: its own lobby between matches (some stay, new ones come, teams again)
    if (pg_running() && !g_ff_lobby && g_shm && g_shm->bots_enabled && !g_shm->lidar_mode) {
        if (pg_after_match(g_roster, g_shm->difficulty)) { g_shm->settings_seq++; save_settings(); }
        return;
    }
    if (!hb_matchmaking || g_ff_lobby || !g_shm || !g_shm->bots_enabled || g_shm->lidar_mode) return;
    int k = bot_pool_rotate(g_roster, g_shm->difficulty);
    if (!k) return;
    g_shm->settings_seq++;
    save_settings();
    logf("bot matchmaking: %d of %d seats from the pool (%d bots), next up %s", k, g_roster.n, bot_pool_size(),
         bot_pool_upcoming(0));
}

// --- the bug report over a match. MCC shows the mouse cursor over a match only for its own menus, so cursor up = the
// pause menu: the "Report bot bug" button shows; F9 opens the window any time in a match. Save writes
// logs\bug_reports\<time>\report.json; the brain (tools/live_bots.py) adds the match recording and the moment to it,
// tools/bug_reports.py lists them for review.
extern uint32_t g_playback;          // botcore.cpp: a Theater film is running
int mcc_menu_state();
void bug_reports_dir(wchar_t* out);  // botcore.cpp
static bool g_bug_open, g_bug_was_open, g_bug_hover, g_bug_from_menu;
static bool g_bug_ui;                // last frame: the report UI is up over the match (the pause menu's button, the window)
static char g_bug_text[1001];

static bool in_match() {
    return bots_title(g_session) && mcc_menu_state() == 1 && !g_playback;
}

// (upstream 0.3.0, build 20261113-1500) Is the pause menu up? On Windows the game shows the cursor there and hides it in
// play. Under Wine / Proton (Steam Deck) the cursor reads as showing all the time, which kept the "Report bot bug" tab up
// through the whole match; there the pause menu is what stops the game: no game tick for a third of a second (the tick
// counter botcore counts in every game). On Windows (no wine_get_version in ntdll) nothing changes.
static bool on_wine() {
    static int wine = -1;
    if (wine < 0) {
        HMODULE nt = GetModuleHandleW(L"ntdll.dll");
        wine = nt && GetProcAddress(nt, "wine_get_version") ? 1 : 0;
    }
    return wine == 1;
}

static bool cursor_up() {
    if (on_wine() && g_shm) {
        static uint32_t last_tick;
        static ULONGLONG last_move;
        ULONGLONG now = GetTickCount64();
        if (g_shm->game_tick != last_tick || !last_move) { last_tick = g_shm->game_tick; last_move = now; }
        return now - last_move > 330;
    }
    CURSORINFO ci{ sizeof ci };
    return GetCursorInfo(&ci) && (ci.flags & CURSOR_SHOWING) && GetForegroundWindow() == g_hwnd;
}

static void save_bug_report() {
    SYSTEMTIME st;
    GetLocalTime(&st);
    char stamp[32];
    sprintf_s(stamp, "%04d%02d%02d-%02d%02d%02d", st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond);
    wchar_t dir[MAX_PATH], file[MAX_PATH];
    bug_reports_dir(dir);
    swprintf_s(file, L"%s\\%S", dir, stamp);
    CreateDirectoryW(file, nullptr);
    swprintf_s(file, L"%s\\%S\\report.json", dir, stamp);
    FILE* f = _wfopen(file, L"wb");
    if (!f) { logf("bug report: cannot write %S", stamp); return; }
    fprintf(f, "{\"time\": \"%04d-%02d-%02d %02d:%02d:%02d\", \"unix\": %lld, \"title\": %ld, \"how\": \"%s\", \"description\": \"",
            st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond, (long long)_time64(nullptr), (long)g_session,
            g_bug_from_menu ? "pause menu" : "F9");
    for (const unsigned char* p = (const unsigned char*)g_bug_text; *p; p++) {   // JSON string (UTF-8 kept as is)
        if (*p == '"' || *p == '\\') fprintf(f, "\\%c", *p);
        else if (*p == '\n') fputs("\\n", f);
        else if (*p == '\t') fputs("\\t", f);
        else if (*p < 0x20) { if (*p != '\r') fprintf(f, "\\u%04x", *p); }
        else fputc(*p, f);
    }
    fputs("\"}\n", f);
    fclose(f);
    strcpy_s(g_shm->notice, "BUG REPORT SAVED|Saved with this match's recording.");
    g_shm->notice_seq++;
    g_bug_text[0] = 0;
    logf("bug report %s saved", stamp);
}

static void make_rtv(IDXGISwapChain* sc) {
    ID3D11Texture2D* back = nullptr;
    if (SUCCEEDED(sc->GetBuffer(0, __uuidof(ID3D11Texture2D), (void**)&back)) && back) {
        g_dev->CreateRenderTargetView(back, nullptr, &g_rtv);
        back->Release();
    }
}

// While the panel is open the lobby must not see the cursor. Its mouse messages were kept from it, but MCC reads the
// cursor's place itself: moving right of the panel slid its roster ("game session") pane open, and the lobby probe, no
// longer seeing the lobby's tiles, closed the panel. Every caller but our own frame (t_ours) gets the cursor parked
// where it was when the panel opened (on the BOTS tile, where the lobby has nothing of its own); its raw mouse input is
// kept from it too (wndproc).
typedef BOOL(WINAPI* cursorpos_fn)(LPPOINT);
static cursorpos_fn o_getcursorpos, o_getphyscursorpos;
static volatile bool g_parked;
static POINT g_park_at;
static thread_local bool t_ours;
static BOOL WINAPI h_getcursorpos(LPPOINT p) {
    if (g_parked && !t_ours && p) { *p = g_park_at; return TRUE; }
    return o_getcursorpos(p);
}
static BOOL WINAPI h_getphyscursorpos(LPPOINT p) {
    if (g_parked && !t_ours && p) { *p = g_park_at; return TRUE; }
    return o_getphyscursorpos(p);
}

// The pad. MCC reads it itself (its lobby: XInput 1.3, XInputGetState), so the panel's A would also be the lobby's A:
// MCC's reads answer "at rest" while the panel is open, and until every button is let go after it closes (the B that
// closed it must not reach the lobby). Our own frame's reads (t_ours; ImGui's backend reads XInput 1.4 anyway) get the
// real pad
typedef DWORD(WINAPI* xinput_get_fn)(DWORD, XINPUT_STATE*);
static xinput_get_fn o_xinput_get;
// (custom, Nov 23) Project Noble's carnage report left over MCC's own post-game report (pg_mcc_back_wanted): MCC's reads
// see B held for 0.15 s, as if pressed, so MCC goes back to its lobby; with no pad answering, Esc goes to MCC instead
static volatile ULONGLONG g_back_until, g_pad_ok_at;
static volatile LONG g_esc_pass;                 // Esc messages let through to MCC (the down and the up)
// (Nov 23, the owner: the launcher to press his LB + RB shortcut as recorded controller presses) LB + RB as MCC's own
// reads of the pad see it (the launcher's presses go in there, the player's too), taken as the shortcut on the next frame
static volatile bool g_mcc_chord;
// (Nov 23, the owner: a match ended with no carnage report or credits) LB + RB pressed in the match (an armor ability and
// a reload together) stayed taken until the overlay's next frame, the post-game screen's, and opened Project Noble at its
// menu before the match's end was seen: so in a match it is never taken, and for 5 s after one none is (g_match_at)
static volatile ULONGLONG g_match_at;            // MCC last seen in a match (its menu byte 1)
static DWORD WINAPI h_xinput_get(DWORD user, XINPUT_STATE* st) {
    DWORD r = o_xinput_get(user, st);
    if (r == ERROR_SUCCESS && st && !t_ours) {
        static WORD was[4];
        const WORD both = XINPUT_GAMEPAD_LEFT_SHOULDER | XINPUT_GAMEPAD_RIGHT_SHOULDER;
        bool in_match = mcc_menu_state() == 1;
        if (in_match) { g_match_at = GetTickCount64(); g_mcc_chord = false; }
        if (user < 4) {
            if (!in_match && (st->Gamepad.wButtons & both) == both && (was[user] & both) != both) g_mcc_chord = true;
            was[user] = st->Gamepad.wButtons;
        }
        g_pad_ok_at = GetTickCount64();
        if (g_pad_held) memset(&st->Gamepad, 0, sizeof st->Gamepad);
        // (upstream 0.3.0, build 20261118-2107) the lobby with the BOTS tile up: MCC never sees the stick presses, both
        // of which open the panel (a Steam Deck: the first stick down reached MCC and opened its chat or its save menu,
        // then the panel took the pad and that menu could not be left: the game looked frozen)
        else if (g_show_tile) st->Gamepad.wButtons &= (WORD)~(XINPUT_GAMEPAD_LEFT_THUMB | XINPUT_GAMEPAD_RIGHT_THUMB);
        if (GetTickCount64() < g_back_until) {
            memset(&st->Gamepad, 0, sizeof st->Gamepad);
            st->Gamepad.wButtons = XINPUT_GAMEPAD_B;
            st->dwPacketNumber += 0x40000;              // (a state of its own while held)
        }
        menu_route_pad(st);                             // (Nov 23: the menu route's presses, menu_route.cpp)
    }
    return r;
}
static void mcc_send_back() {
    if (GetTickCount64() - g_pad_ok_at < 2000) { g_back_until = GetTickCount64() + 150; logf("proving grounds: B sent to MCC"); return; }
    InterlockedExchange(&g_esc_pass, 2);
    PostMessageW(g_hwnd, WM_KEYDOWN, VK_ESCAPE, 0x00010001);
    PostMessageW(g_hwnd, WM_KEYUP, VK_ESCAPE, 0xC0010001);
    logf("proving grounds: Esc sent to MCC");
}
// each frame over the lobby: both sticks pressed together open or close the panel (MCC's lobby has no use for that);
// B at its top level backs out of it (in a list or a dialog, B is theirs: ImGui and the panel close those); which
// device was used last
static void pad_frame() {
    bool any = false;
    for (int k = ImGuiKey_GamepadStart; k <= ImGuiKey_GamepadRStickDown; k++) any |= ImGui::IsKeyDown((ImGuiKey)k);
    if (any) g_pad_last = true;
    if (g_show_tile && !pg_visible()) {                  // (Project Noble's screens take the pad themselves)
        bool l3 = ImGui::IsKeyDown(ImGuiKey_GamepadL3), r3 = ImGui::IsKeyDown(ImGuiKey_GamepadR3);
        if ((l3 && ImGui::IsKeyPressed(ImGuiKey_GamepadR3, false)) || (r3 && ImGui::IsKeyPressed(ImGuiKey_GamepadL3, false))) {
            if (g_panel) play_sound(PS_BACK, g_sounds);
            g_panel = !g_panel;
        } else if (g_panel && !g_popup_before && ImGui::IsKeyPressed(ImGuiKey_GamepadFaceRight, false)) {
            g_panel = false;
            play_sound(PS_BACK, g_sounds);
        }
    }
    // (Nov 19, the owner: "we mostly use controllers") both triggers together open Project Noble, as both sticks open
    // BOTS (P on the keys in Reach's lobby); (Nov 23) in any of MCC's menus now, not only Reach's lobby; taken on this
    // frame (g_pg_open_req)
    {                                                    // (evidence: both triggers seen, and whether they could open it)
        bool lt = ImGui::IsKeyDown(ImGuiKey_GamepadL1), rt = ImGui::IsKeyDown(ImGuiKey_GamepadR1);   // (LB, RB)
        static bool both_was;
        if (lt && rt && !both_was)
            logf("overlay: LB + RB seen (menus %d, Project Noble up %d, panel %d, a bot's menu %d)", (int)g_menus_now,
                 (int)pg_visible(), (int)g_panel, (int)bot_ui());
        both_was = lt && rt;
    }
    bool mcc_chord = g_mcc_chord;                        // (LB + RB in MCC's own pad reads: the launcher's, the player's)
    g_mcc_chord = false;
    if (mcc_chord) logf("overlay: LB + RB in MCC's pad reads (menus %d, Project Noble up %d)", (int)g_menus_now, (int)pg_visible());
    if (mcc_menu_state() == 1) g_match_at = GetTickCount64();   // (Nov 23: a match, as MCC's reads see it)
    bool after_match = g_match_at && GetTickCount64() - g_match_at < 5000;   // (its end: the credits' to take over)
    if (after_match && mcc_chord) logf("overlay: LB + RB not taken: a match ended under 5 s ago");
    if (g_menus_now && !after_match && !pg_visible() && !g_panel && !bot_ui()) {
        bool lt = ImGui::IsKeyDown(ImGuiKey_GamepadL1), rt = ImGui::IsKeyDown(ImGuiKey_GamepadR1);   // (LB, RB)
        if (mcc_chord ||
            (lt && ImGui::IsKeyPressed(ImGuiKey_GamepadR1, false)) || (rt && ImGui::IsKeyPressed(ImGuiKey_GamepadL1, false)))
            g_pg_open_req = true;
    }
    // (a bot's menu, card, PG; the button that closed one stays held from MCC till let go, in the menus only, Nov 18: in a
    // match MCC's pad is never ours)
    g_pad_held = (g_show_tile && g_panel) || bot_ui() || pg_visible() || (g_pad_held && any && mcc_menu_state() == 0);
}

static DWORD g_esc_eat;              // Esc closed the panel at this tick: its release (and repeats) stay ours
// (custom, Nov 12) where a window message goes (wndproc_route, under g_imgui_lock): on to MCC, kept (0), or Windows'
// default (raw input kept from MCC)
enum { WP_MCC, WP_OURS, WP_DEFAULT };
static int wndproc_route(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
    // (custom, Nov 23) the Esc sent to MCC for Project Noble's carnage report (mcc_send_back): straight to MCC
    if ((msg == WM_KEYDOWN || msg == WM_KEYUP) && wp == VK_ESCAPE && g_esc_pass > 0 && (lp & 0x00FF0000) == 0x00010000 &&
        (lp & 0xFFFF) == 1) {
        InterlockedDecrement(&g_esc_pass);
        return WP_MCC;
    }
    if (msg == WM_KEYDOWN || msg == WM_LBUTTONDOWN || msg == WM_RBUTTONDOWN || msg == WM_MOUSEWHEEL) g_pad_last = false;
    // MCC backs out of the lobby on Esc's release: closing the panel with Esc left the lobby too (live Nov 6), as the
    // pad's B would without g_pad_held
    if (g_esc_eat && (msg == WM_KEYUP || msg == WM_KEYDOWN) && wp == VK_ESCAPE && GetTickCount() - g_esc_eat < 3000) {
        if (msg == WM_KEYUP) {
            g_esc_eat = 0;
            if (g_ready) ImGui_ImplWin32_WndProcHandler(h, msg, wp, lp);   // (Nov 16: ImGui sees Esc let go, so the next counts)
        }
        return WP_OURS;
    }
    // (custom, Nov 11) the session list's bots in a lobby (the slide-out too, where the tile row is out of sight): the
    // mouse goes to our frame, a click on a bot row is ours; a bot's menu or card open takes every key and click, and Esc
    // closes it (the card first) without reaching MCC (its release too: g_esc_eat)
    bool bots_ui = g_ready && bot_ui();
    // (custom, Nov 16) Project Noble's screens up: every key, click and the raw mouse are theirs (Esc too: its release
    // kept from MCC, which would back out of the lobby on it)
    if (g_ready && pg_visible()) {
        if (msg == WM_KEYDOWN && wp == VK_ESCAPE) g_esc_eat = GetTickCount() | 1;
        ImGui_ImplWin32_WndProcHandler(h, msg, wp, lp);
        if (msg == WM_INPUT) return WP_DEFAULT;
        bool mouse = msg >= WM_MOUSEFIRST && msg <= WM_MOUSELAST;
        bool keys = msg >= WM_KEYFIRST && msg <= WM_KEYLAST;
        return mouse || keys ? WP_OURS : WP_MCC;
    }
    // (Nov 23, the owner: the launcher to open Project Noble at MCC's main menu, as LB + RB does) the launcher's route
    // posts this message once MCC's main menu is up (its own pad presses never reach the pad reader LB + RB is read
    // with): Project Noble opens as from the triggers, on the next frame
    static UINT open_msg = RegisterWindowMessageW(L"ProjectNoble.Open");
    if (g_ready && open_msg && msg == open_msg) {
        logf("overlay: the launcher asked Project Noble to open (menus %d)", (int)g_menus_now);
        g_pg_open_req = true;
        g_mcc_untouched = !pg_running();         // (opened now, at MCC's main menu, nothing pressed there yet)
        return WP_OURS;
    }
    // (Nov 23) the badge clicked, in any of MCC's menus: Project Noble opens (the click and its release kept from MCC)
    if (g_ready && g_menus_now && g_badge_x1 > g_badge_x0 && !bots_ui && !g_panel &&
        (msg == WM_LBUTTONDOWN || msg == WM_LBUTTONUP)) {
        int mx = (short)LOWORD(lp), my = (short)HIWORD(lp);
        if (mx >= g_badge_x0 && mx <= g_badge_x1 && my >= g_badge_y0 && my <= g_badge_y1) {
            if (msg == WM_LBUTTONDOWN) g_pg_open_req = true;
            return WP_OURS;
        }
    }
    if (g_ready && g_show_tile && reach_lobby() && !bots_ui && !g_panel && msg == WM_KEYDOWN && wp == 'P' && !(lp & (1 << 30))) {
        g_pg_open_req = true;                                  // (opened on the next frame, ImGui's own thread)
        return WP_OURS;
    }
    if (g_ready && (g_show_tile || g_sess_drawn || bots_ui)) {
        if (bots_ui && msg == WM_KEYDOWN && wp == VK_ESCAPE) {
            if (g_bot_card) g_bot_card = false;
            g_bot_menu = -1;
            play_sound(PS_BACK, g_sounds);
            g_esc_eat = GetTickCount() | 1; return WP_OURS;
        }
        bool typing = g_panel && ImGui::GetIO().WantTextInput;   // a bot's name being typed: B and Esc are its
        if (g_show_tile && !bots_ui) {
            if (!typing && msg == WM_KEYDOWN && wp == 'B' && !(lp & (1 << 30))) { g_panel = !g_panel; return WP_OURS; }
            if (!typing && msg == WM_KEYDOWN && wp == VK_ESCAPE && g_panel && !ImGui::IsPopupOpen("", ImGuiPopupFlags_AnyPopupId)) {
                g_panel = false; play_sound(PS_BACK, g_sounds);   // (a confirmation open: Esc closes just that)
                g_esc_eat = GetTickCount() | 1; return WP_OURS;
            }
        }
        ImGui_ImplWin32_WndProcHandler(h, msg, wp, lp);
        bool mouse = msg >= WM_MOUSEFIRST && msg <= WM_MOUSELAST;
        bool keys = msg >= WM_KEYFIRST && msg <= WM_KEYLAST;
        if ((g_panel || bots_ui) && msg == WM_INPUT) return WP_DEFAULT;   // (raw input: not passed on)
        if (((g_panel || bots_ui) && (mouse || keys)) ||
            ((g_hover_tile || g_hover_pg || g_sess_hover >= 0) && mouse && msg != WM_MOUSEMOVE)) return WP_OURS;   // ours
    } else if (g_ready && in_match()) {                         // the bug report over a match
        bool typing = g_bug_open && ImGui::GetIO().WantTextInput;
        if (!typing && msg == WM_KEYDOWN && wp == VK_F9 && !(lp & (1 << 30))) { g_bug_open = !g_bug_open; return WP_OURS; }
        // ImGui hears the game's input only while the report UI is up: fed in play it queued every key and letter
        // typed, with no frame to take them, and F9's window took the backlog as typing; its WM_SETCURSOR answer put
        // the arrow over the game ("windows mouse cursor flickering over gameplay")
        if (g_bug_open || g_bug_ui) ImGui_ImplWin32_WndProcHandler(h, msg, wp, lp);
        bool mouse = msg >= WM_MOUSEFIRST && msg <= WM_MOUSELAST;
        bool keys = msg >= WM_KEYFIRST && msg <= WM_KEYLAST;
        if (g_bug_open && (mouse || keys || msg == WM_INPUT)) return WP_OURS;   // typing never reaches the game
        if (g_bug_hover && mouse && msg != WM_MOUSEMOVE) return WP_OURS;
    }
    return WP_MCC;
}
// (custom, Nov 12) MCC's window messages: routed under the lock the drawing holds (g_imgui_lock), then passed on with
// it let go (MCC's own procedure may wait on its render thread, which may be waiting for the lock). A fault in the
// routing leaves the message to MCC rather than closing it
static LRESULT CALLBACK wndproc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
    static DWORD told_thread;
    if (!told_thread) { told_thread = GetCurrentThreadId(); logf("overlay: MCC's window messages on thread %lu", told_thread); }
    int route = WP_MCC;
    EnterCriticalSection(&g_imgui_lock);
    __try {
        route = wndproc_route(h, msg, wp, lp);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        static bool told;
        if (!told) { told = true; logf("overlay: fault %08lx routing window message %04x: passed to MCC", GetExceptionCode(), msg); }
        route = WP_MCC;
    }
    LeaveCriticalSection(&g_imgui_lock);
    if (route == WP_OURS) return 0;
    if (route == WP_DEFAULT) return DefWindowProcW(h, msg, wp, lp);
    return CallWindowProcW(o_wndproc, h, msg, wp, lp);
}

// A notice from the brain (LiDAR: "JUMP LEARNED|Every bot will use it ..."; the AI director's calls),
// drawn over the game whenever notice_seq changes: 3.5 s, longer for a long line (time to read it, up
// to 7 s), top centre, MCC's dark panel and blue frame, a gold title. No window, so it never takes the
// mouse or keys from the game.
static uint32_t g_notice_seq;
static DWORD g_notice_at, g_notice_ms = 3500;

static bool notice_active() {
    if (g_shm->notice_seq != g_notice_seq) {
        g_notice_seq = g_shm->notice_seq;
        g_notice_at = GetTickCount();
        size_t n = strnlen(g_shm->notice, 128);
        g_notice_ms = 3500 + (n > 50 ? (DWORD)(n - 50) * 45 : 0);
        if (g_notice_ms > 7000) g_notice_ms = 7000;
        if (g_shm->notice[0] == '!') g_notice_ms = 7000;   // (upstream 0.3.0, build 20261118-2107) a warning card: 7 s
    }
    return g_notice_at && GetTickCount() - g_notice_at < g_notice_ms;
}

static void draw_notice() {
    char text[129];
    memcpy(text, g_shm->notice, 128);
    text[128] = 0;
    char* line = strchr(text, '|');
    if (line) *line++ = 0;
    // (upstream 0.3.0, build 20261118-2107) a title starting "!" is a warning (tools/live_bots.py speed_note: "BOT
    // PERFORMANCE LOW"): see-through, a red outline and a warning triangle, 7 s (notice_active); the "!" itself is not
    // drawn in the title
    bool warn = text[0] == '!';
    const char* title = warn ? text + 1 : text;
    float t = (GetTickCount() - g_notice_at) / 1000.0f, end = g_notice_ms / 1000.0f;
    float a = t < 0.15f ? t / 0.15f : (t > end - 0.6f ? (end - t) / 0.6f : 1.0f);   // fade in, hold, fade out
    if (a <= 0) return;
    ImGuiIO& io = ImGui::GetIO();
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    ui_page pg = mcc_content(io.DisplaySize.x, io.DisplaySize.y);    // (MCC's page: 16:10 and 32:9 alike)
    float h = pg.h, ts = h * 0.036f, ls = h * 0.022f;
    int A = (int)(a * 255);
    if (warn) {
        // a small card in the page's upper right corner (it spread across the whole top of a Steam Deck's screen): the
        // title on one line beside the triangle, the line wrapped under it at a fixed narrow width
        float wt = h * 0.022f, wl = h * 0.016f, pad = h * 0.012f, maxw = h * 0.34f;
        ImVec2 tz = g_font_label->CalcTextSizeA(wt, 1e9f, 0, title);
        float tri = tz.y * 1.05f, gap = pad * 0.7f;
        float cw = ui_max(tz.x + tri + gap, ui_min(maxw, line ? g_font_small->CalcTextSizeA(wl, 1e9f, 0, line).x : 0.0f));
        ImVec2 lz = line ? g_font_small->CalcTextSizeA(wl, 1e9f, cw, line) : ImVec2(0, 0);
        float bw = cw + pad * 2, bh2 = tz.y + (line ? lz.y + pad * 0.5f : 0.0f) + pad * 2;
        ImVec2 q1(pg.x0 + pg.w - h * 0.02f, pg.y0 + h * 0.02f + bh2), q0(q1.x - bw, q1.y - bh2);
        dl->AddRectFilled(q0, q1, IM_COL32(40, 6, 6, (int)(a * 110)), h * 0.006f);       // see-through
        dl->AddRect(q0, q1, IM_COL32(235, 45, 45, (int)(a * 240)), h * 0.006f, 0, 2.0f);
        float tx = q0.x + pad, ty = q0.y + pad;
        ImVec2 a0(tx + tri * 0.5f, ty), a1(tx + tri, ty + tri * 0.9f), a2(tx, ty + tri * 0.9f);
        dl->AddTriangleFilled(a0, a1, a2, IM_COL32(235, 45, 45, A));
        ImVec2 bsz = g_font_label->CalcTextSizeA(wt * 0.8f, 1e9f, 0, "!");               // (the triangle's own mark)
        dl->AddText(g_font_label, wt * 0.8f, ImVec2(tx + (tri - bsz.x) * 0.5f, ty + tri * 0.5f - bsz.y * 0.45f),
                    IM_COL32(255, 255, 255, A), "!");
        dl->AddText(g_font_label, wt, ImVec2(tx + tri + gap, ty), IM_COL32(255, 90, 90, A), title);
        if (line)
            dl->AddText(g_font_small, wl, ImVec2(tx, ty + tz.y + pad * 0.5f), IM_COL32(240, 236, 236, A), line, nullptr, cw);
        return;
    }
    ImVec2 tsz = g_font_label->CalcTextSizeA(ts, 1e9f, 0, text);
    ImVec2 lsz = line ? g_font_small->CalcTextSizeA(ls, 1e9f, 0, line) : ImVec2(0, 0);
    float w = (tsz.x > lsz.x ? tsz.x : lsz.x) + h * 0.06f, bh = tsz.y + lsz.y + h * 0.035f;
    ImVec2 p0(io.DisplaySize.x * 0.5f - w * 0.5f, pg.y0 + h * 0.17f), p1(p0.x + w, p0.y + bh);
    dl->AddRectFilled(p0, p1, IM_COL32(6, 18, 28, (int)(a * 215)));
    dl->AddRect(p0, p1, IM_COL32(110, 200, 255, (int)(a * 230)), 0, 0, 2.0f);
    dl->AddRectFilled(p0, ImVec2(p0.x + h * 0.006f, p1.y), IM_COL32(255, 201, 77, A));          // gold edge
    dl->AddText(g_font_label, ts, ImVec2(p0.x + (w - tsz.x) * 0.5f, p0.y + h * 0.012f), IM_COL32(255, 210, 100, A), text);
    if (line)
        dl->AddText(g_font_small, ls, ImVec2(p0.x + (w - lsz.x) * 0.5f, p0.y + h * 0.016f + tsz.y),
                    IM_COL32(225, 236, 245, A), line);
}

static HRESULT __stdcall h_present(IDXGISwapChain* sc, UINT sync, UINT flags) {
    volatile bool held = false;                               // (custom, Nov 12) g_imgui_lock: let go on a fault too
    __try {
        if (!g_ready && g_shm && !g_overlay_off) {
            EnterCriticalSection(&g_imgui_lock); held = true;     // (after a fault: MCC's window thread may be in ImGui)
            if (SUCCEEDED(sc->GetDevice(__uuidof(ID3D11Device), (void**)&g_dev))) {
                g_dev->GetImmediateContext(&g_ctx);
                DXGI_SWAP_CHAIN_DESC d;
                sc->GetDesc(&d);
                g_hwnd = d.OutputWindow;
                ImGui::CreateContext();
                ImGuiIO& io = ImGui::GetIO();
                io.IniFilename = nullptr;
                float px = (float)d.BufferDesc.Height / 1080.0f;
                ImFontConfig fc; fc.OversampleH = 2;
                g_font_small = io.Fonts->AddFontFromFileTTF("C:\\Windows\\Fonts\\bahnschrift.ttf", 22.0f * px, &fc);
                g_font_label = io.Fonts->AddFontFromFileTTF("C:\\Windows\\Fonts\\bahnschrift.ttf", 40.0f * px, &fc);
                if (!g_font_small) g_font_small = g_font_label = io.Fonts->AddFontDefault();   // fallback
                io.FontDefault = g_font_small;
                ImGui::StyleColorsDark();
                ImGuiStyle& st = ImGui::GetStyle();
                st.WindowRounding = 0; st.FrameRounding = 0; st.WindowBorderSize = 2;
                st.Colors[ImGuiCol_WindowBg] = ImVec4(0.03f, 0.08f, 0.12f, 0.94f);
                st.Colors[ImGuiCol_Border] = ImVec4(0.43f, 0.78f, 1.0f, 0.9f);
                st.Colors[ImGuiCol_TitleBgActive] = ImVec4(0.06f, 0.2f, 0.3f, 1);
                st.Colors[ImGuiCol_FrameBg] = ImVec4(0.08f, 0.18f, 0.26f, 1);
                st.Colors[ImGuiCol_SliderGrab] = ImVec4(0.45f, 0.8f, 1.0f, 1);
                st.Colors[ImGuiCol_CheckMark] = ImVec4(0.45f, 0.8f, 1.0f, 1);
                st.Colors[ImGuiCol_Button] = ImVec4(0.08f, 0.2f, 0.3f, 1);
                st.Colors[ImGuiCol_ButtonHovered] = ImVec4(0.15f, 0.38f, 0.55f, 1);
                ImGui_ImplWin32_Init(g_hwnd);
                ImGui_ImplDX11_Init(g_dev, g_ctx);
                make_rtv(sc);
                // (custom, Nov 12) once: started again after a fault, a second hook made MCC's procedure ours and every
                // message called itself without end
                if (!o_wndproc) o_wndproc = (WNDPROC)SetWindowLongPtrW(g_hwnd, GWLP_WNDPROC, (LONG_PTR)wndproc);
                g_ready = true;
                // (upstream 0.3.0, build 20261119-1940) tools/loading_tag.py: the loading banner closes. (custom) once:
                // the handle is kept, so the named event lives while the mod is loaded (ready again after a fault: no
                // second handle)
                static HANDLE ready_event;
                if (!ready_event) ready_event = CreateEventW(nullptr, TRUE, TRUE, L"Local\\PPG_overlay_ready");
                logf("overlay ready (window %p)", g_hwnd);
                logf("overlay: drawing on thread %lu", GetCurrentThreadId());
            }
            held = false; LeaveCriticalSection(&g_imgui_lock);
        }
        if (g_ready) {
            DXGI_SWAP_CHAIN_DESC scd;                             // the back buffer's size (MCC lays out on it)
            if (SUCCEEDED(sc->GetDesc(&scd))) {
                RECT cr{};
                GetClientRect(g_hwnd, &cr);
                if (scd.BufferDesc.Width != (UINT)g_bb_w || scd.BufferDesc.Height != (UINT)g_bb_h)
                    logf("overlay: back buffer %ux%u, window client %ldx%ld", scd.BufferDesc.Width, scd.BufferDesc.Height,
                         cr.right - cr.left, cr.bottom - cr.top);
                g_bb_w = (float)scd.BufferDesc.Width; g_bb_h = (float)scd.BufferDesc.Height;
            }
            static unsigned frame;
            if (bots_title(g_session) && frame++ % 8 == 0) probe_lobby(sc);   // the lobby must be on screen
            pool_after_match();                                   // (Bot Matchmaking: the next bots, once a match ends)
            // (custom, Nov 11) the session list's bots: wherever MCC's list stands in a lobby's menus (probe_session)
            static unsigned sframe;
            bool lobby = bots_title(g_session) && mcc_menu_state() == 0 && !g_playback;
            if (!lobby) { g_sess_x1 = 0; g_sess_miss = 0; }
            else if (sframe++ % 4 == 0) probe_session(sc);
            g_show_tile = in_ce_menus();
            if (!g_show_tile) g_panel = false;
            if (!lobby || g_panel) { g_bot_menu = -1; g_bot_card = false; }   // (a bot's menu, card: the lobby's only)
            // (custom, Nov 16) Project Noble: its screens over Halo: Reach's lobby; away from it (a match, the carnage
            // report) its session still moves on (the launch, the match's end), with nothing drawn
            // (custom, Nov 18) the launch: MCC's countdown greys its OPTIONS tile (probe_lobby "not seen"), so Project
            // Noble's launch screen is kept up over the countdown by this, in Reach's menus, till the game
            bool pg_hold = pg_launching() && reach_lobby() && bots_title(g_session) && mcc_menu_state() == 0 && !g_playback;
            // (custom, Nov 18) a joined PC friend's copy follows the host's Project Noble (pg_link.cpp): its screens in
            // MCC's menus here, whether or not this PC's lobby probe or title read sees a guest's lobby (the host's state
            // comes only while the two share its Reach lobby: 4 s without it, the following ends)
            EnterCriticalSection(&g_imgui_lock); held = true;
            pg_follow_poll();
            held = false; LeaveCriticalSection(&g_imgui_lock);
            bool pg_follow = pg_following() && mcc_menu_state() == 0 && !g_playback;
            // (custom, Nov 23) a Project Noble match just ended: its credits and carnage report over MCC's own post-game
            // report (MCC's lobby not seen), till they are left and MCC is sent its Back (pg_mcc_back_wanted)
            bool pg_post = pg_postgame() && reach_lobby() && bots_title(g_session) && mcc_menu_state() == 0 && !g_playback &&
                           !g_lobby_visible;
            if (pg_mcc_back_wanted()) mcc_send_back();
            bool pg_lobby = (g_show_tile && reach_lobby()) || pg_hold || pg_follow || pg_post;
            // (Nov 23) MCC's menus anywhere: the badge and LB + RB; Project Noble opened away from Reach's lobby stays drawn
            // there while it is up and MCC stays in its menus (its own lobby, when it comes, takes over as before)
            // (Nov 23, the owner's test: the triggers did nothing outside the lobby) MCC's menu byte was only ever read in
            // its custom game lobbies (0); any value but 1 (a match) and -1 (not read) counts as its menus now, and each
            // value it takes is logged, for the evidence
            {
                static int seen_state = -99;
                int ms = mcc_menu_state();
                if (ms != seen_state) { logf("overlay: MCC's menu byte %d (session title %ld)", ms, (long)g_session); seen_state = ms; }
                g_menus_now = ms != 1 && ms != -1 && !g_playback;
            }
            // (a route running keeps it drawn: MCC leaves the lobby under it on the way to its Theater)
            if (!g_menus_now || !pg_running() || (pg_lobby && menu_route_state() != 1)) g_pg_anywhere = false;
            pg_lobby = pg_lobby || g_pg_anywhere;
            // (Nov 23, the owner: "number 3 it right") opened away from Reach's lobby and its screens need it now (the
            // search, Custom Game): MCC is walked there behind them (menu_route.cpp), once each time it is opened away
            static bool route_asked, theater_asked, untouched_ran;
            if (g_mcc_untouched) {                   // (gone once MCC may have moved: Project Noble down, or a match)
                if (pg_running()) untouched_ran = true;
                if (!g_menus_now || (untouched_ran && !pg_visible())) { g_mcc_untouched = false; untouched_ran = false; }
            }
            if (!g_pg_anywhere) route_asked = false;
            else if (!route_asked && menu_route_state() != 1 && pg_wants_lobby() && !pg_lobby_screen_live()) {
                route_asked = true;
                menu_route_start(MR_LOBBY, g_mcc_untouched);
                g_mcc_untouched = false;
            }
            // (Nov 23, the owner's recorded route) Theater's pages need MCC's own Theater: walked there the same way, once
            // each time they are opened (Project Noble drawn there as anywhere else in MCC's menus)
            if (!pg_running() || !pg_wants_theater()) theater_asked = false;
            else if (!theater_asked && g_menus_now && menu_route_state() != 1 && !pg_theater_live()) {
                theater_asked = true;
                g_pg_anywhere = true;
                menu_route_start(MR_THEATER, g_mcc_untouched);
                g_mcc_untouched = false;
            }
            if (pg_running() && !pg_lobby) {
                EnterCriticalSection(&g_imgui_lock); held = true;
                pg_env pe{};
                pg_env_fill(pe, false);
                if (pg_frame(pe)) { g_shm->settings_seq++; save_settings(); }
                held = false; LeaveCriticalSection(&g_imgui_lock);
            }
            bool pg_up = pg_lobby && pg_visible();
            if (pg_up) { g_panel = false; g_bot_menu = -1; g_bot_card = false; }
            bool ours = (g_show_tile && g_panel) || bot_ui() || pg_up;   // (MCC's cursor held where it was under our UI)
            if (ours && !g_parked && o_getcursorpos) { o_getcursorpos(&g_park_at); g_parked = true; }
            else if (!ours) g_parked = false;                     // (closed: the lobby sees the cursor again)
            bool notice = notice_active();
            bool match = !g_show_tile && in_match();
            if (!match) g_bug_open = false;
            bool pause = match && cursor_up();
            bool bug = match && (pause || g_bug_open);
            g_bug_ui = bug;
            if (!bug) g_bug_hover = false;
            // (custom, Nov 13: sessionbots= puts a bot in MCC's own list; the drawn rows step aside so MCC's shows alone)
            bool sess = lobby && !g_panel && !g_bot_card && !pg_up && g_sess_x1 > 0 && g_shm && g_shm->bots_enabled &&
                        !g_shm->lidar_mode && !g_sessionbots;
            g_sess_drawn = sess;
            if (!sess) g_sess_hover = -1;
            if (g_show_tile || notice || bug || sess || bot_ui() || pg_hold || pg_follow || pg_post || g_menus_now) {
                EnterCriticalSection(&g_imgui_lock); held = true;  // (custom, Nov 12: MCC's window thread feeds ImGui too)
                ImGuiIO& gio = ImGui::GetIO();
                if (bug && g_bug_open && !g_bug_was_open) {          // F9 opened the window: nothing typed before is its text
                    gio.ClearEventsQueue();
                    gio.ClearInputKeys();
                }
                // the OS cursor is ours to change only under our own UI (the lobby's panel, the report window, the pause
                // menu's button): over play a notice's frame set the arrow on the game's hidden cursor
                if (g_show_tile || bug || bot_ui()) gio.ConfigFlags &= ~ImGuiConfigFlags_NoMouseCursorChange;
                else gio.ConfigFlags |= ImGuiConfigFlags_NoMouseCursorChange;
                ImGui_ImplDX11_NewFrame();
                t_ours = true;                                       // (our frame reads the real cursor)
                ImGui_ImplWin32_NewFrame();
                t_ours = false;
                {                                                    // window units onto the whole back buffer
                    ImGuiIO& fio = ImGui::GetIO();
                    if (fio.DisplaySize.x > 0 && fio.DisplaySize.y > 0 && g_bb_w > 0 && g_bb_h > 0)
                        fio.DisplayFramebufferScale = ImVec2(g_bb_w / fio.DisplaySize.x, g_bb_h / fio.DisplaySize.y);
                }
                ImGui::GetIO().MouseDrawCursor = bug && g_bug_open && !pause;   // the game hides the cursor in play
                // keyboard navigation (Tab, arrows, Space / Enter, Esc) while the panel is open: every control by keys
                // (the keyboard pass: without it Tab reached only the two text boxes); off otherwise, so the lobby's
                // own Enter can never press the BOTS tile
                const int NAV = ImGuiConfigFlags_NavEnableKeyboard | ImGuiConfigFlags_NavEnableGamepad;   // (and the pad's)
                if (g_show_tile && g_panel) ImGui::GetIO().ConfigFlags |= NAV;
                else ImGui::GetIO().ConfigFlags &= ~NAV;
                ImGui::NewFrame();
                pad_frame();
                if (bug) {
                    ImVec2 bb = bb_size();
                    bug_report_env be{ ui_scale(), g_font_small, pause, &g_bug_open,
                                       g_bug_text, (int)sizeof g_bug_text, false, bb.x, bb.y };
                    bool saved = bug_report_ui(be);
                    if (g_bug_open && !g_bug_was_open) g_bug_from_menu = pause;   // how it was opened, for the report
                    if (saved) save_bug_report();
                    g_bug_hover = be.hovered;
                }
                g_bug_was_open = g_bug_open;
                // shared.h ui_up: the bug report window is open over the match (typing goes on there). (Not MCC's own
                // menus: told by the cursor, which shows in play too while MCC has not taken the mouse)
                if (g_shm) g_shm->ui_up = (bug && g_bug_open) ? 1u : 0u;
                // the tile draws on the foreground layer, over every window: with the panel open it is
                // left out (it drew over the panel's header), and takes no clicks
                if (g_show_tile && !g_panel && !bot_ui() && !pg_up) draw_tile((float)ImGui::GetTime());   // (a bot's menu: over it)
                else g_hover_tile = false;
                if (pg_lobby && !pg_post && !g_panel && !bot_ui() && !pg_up) draw_pg_tile((float)ImGui::GetTime());
                else g_hover_pg = false;
                if (sess) draw_session((float)ImGui::GetTime());     // (the bots in MY GAME SESSION, where it stands)
                if (g_bot_card) draw_card();                         // (a picked bot: its card, else its menu)
                else if (g_bot_menu >= 0) draw_bot_menu();
                bot_emblems_frame();
                if (g_show_tile && g_panel) draw_panel();
                // (Nov 23) the badge in MCC's menus while none of ours is up over them (in Reach's lobby too)
                if (g_menus_now && !pg_up && !g_panel && !bot_ui() && !pg_post) draw_pg_badge();
                else { g_badge_x0 = g_badge_x1 = 0; }
                if ((pg_lobby || g_menus_now) && !pg_post && g_pg_open_req && !g_panel && !bot_ui() && !pg_visible()) {
                    bool away = !pg_lobby;                           // (opened away from Reach's lobby: drawn where it is)
                    pg_open();
                    play_sound(PS_OPEN, g_sounds);
                    if (away) { g_pg_anywhere = true; pg_lobby = true; logf("project noble: opened from MCC's menus (LB + RB or the badge)"); }
                }
                g_pg_open_req = false;
                if (pg_lobby && pg_running()) {                      // (Project Noble over everything of ours)
                    pg_env pe{};
                    pg_env_fill(pe, !pg_post);                       // (Nov 23: over MCC's post-game report, no lobby)
                    pe.postgame = pg_post;
                    if (pg_frame(pe)) { g_shm->settings_seq++; save_settings(); }
                }
                g_popup_before = ImGui::IsPopupOpen("", ImGuiPopupFlags_AnyPopupId | ImGuiPopupFlags_AnyPopupLevel);
                if (notice) draw_notice();
                ImGui::Render();
                g_ctx->OMSetRenderTargets(1, &g_rtv, nullptr);
                ImGui_ImplDX11_RenderDrawData(ImGui::GetDrawData());
                held = false; LeaveCriticalSection(&g_imgui_lock);
            } else g_pad_held = false;   // (custom, Nov 18) none of ours up: the pad is MCC's (pad_frame runs in the frame
                                         // only; a joined friend's pad stayed held from the launch screen into the match)
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        // (custom, Nov 12) said in the log (none was: a fault left no trace), the lock let go, the overlay made again;
        // a third fault turns it off until MCC restarts (MCC's input all its own again)
        static int faults = 0;
        faults++;
        logf("overlay: fault %08lx while drawing (%d): %s", GetExceptionCode(), faults,
             faults < 3 ? "the overlay starts again" : "the overlay is off until MCC restarts");
        if (held) { held = false; LeaveCriticalSection(&g_imgui_lock); }
        g_ready = false;
        g_panel = false; g_bot_menu = -1; g_bot_card = false;  // (nothing of ours left holding MCC's cursor or pad)
        g_parked = false; g_pad_held = false;
        if (faults >= 3) g_overlay_off = true;
    }
    return o_present(sc, sync, flags);
}

static HRESULT __stdcall h_resize(IDXGISwapChain* sc, UINT n, UINT w, UINT h, DXGI_FORMAT f, UINT fl) {
    if (g_rtv) { g_rtv->Release(); g_rtv = nullptr; }
    HRESULT r = o_resize(sc, n, w, h, f, fl);
    if (g_ready) make_rtv(sc);
    return r;
}

// Present/ResizeBuffers addresses from a throwaway swap chain's vtable (they are shared by all
// swap chains in the process).
bool overlay_start() {
    InitializeCriticalSection(&g_imgui_lock);                // (custom, Nov 12: before any hook can draw or route)
    g_exe = (uint8_t*)GetModuleHandleW(nullptr);
    WNDCLASSEXW wc{ sizeof wc, CS_CLASSDC, DefWindowProcW, 0, 0, GetModuleHandleW(nullptr), 0, 0, 0, 0, L"botcore_dummy", 0 };
    RegisterClassExW(&wc);
    HWND hw = CreateWindowW(L"botcore_dummy", L"", WS_OVERLAPPEDWINDOW, 0, 0, 100, 100, 0, 0, wc.hInstance, 0);
    DXGI_SWAP_CHAIN_DESC d{};
    d.BufferCount = 1; d.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM; d.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    d.OutputWindow = hw; d.SampleDesc.Count = 1; d.Windowed = TRUE;
    IDXGISwapChain* sc = nullptr; ID3D11Device* dev = nullptr; ID3D11DeviceContext* ctx = nullptr;
    HRESULT hr = D3D11CreateDeviceAndSwapChain(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, nullptr, 0,
                                               D3D11_SDK_VERSION, &d, &sc, &dev, nullptr, &ctx);
    if (FAILED(hr)) { logf("overlay: dummy swap chain failed %08lx", hr); DestroyWindow(hw); return false; }
    void** vt = *(void***)sc;
    void* present = vt[8], *resize = vt[13];
    sc->Release(); dev->Release(); ctx->Release();
    DestroyWindow(hw);
    UnregisterClassW(L"botcore_dummy", wc.hInstance);
    void* createfile = GetProcAddress(GetModuleHandleW(L"kernelbase.dll"), "CreateFileW");
    bool ok = MH_CreateHook(present, (void*)&h_present, (void**)&o_present) == MH_OK &&
              MH_CreateHook(resize, (void*)&h_resize, (void**)&o_resize) == MH_OK &&
              MH_CreateHook(createfile, (void*)&h_createfile, (void**)&o_createfile) == MH_OK &&
              MH_EnableHook(present) == MH_OK && MH_EnableHook(resize) == MH_OK && MH_EnableHook(createfile) == MH_OK;
    logf("overlay hooks %s", ok ? "on" : "FAILED");
    HMODULE u32 = GetModuleHandleW(L"user32.dll");                   // (the cursor kept from the lobby: h_getcursorpos)
    void* gcp = u32 ? (void*)GetProcAddress(u32, "GetCursorPos") : nullptr;
    void* gpcp = u32 ? (void*)GetProcAddress(u32, "GetPhysicalCursorPos") : nullptr;
    bool cur = gcp && MH_CreateHook(gcp, (void*)&h_getcursorpos, (void**)&o_getcursorpos) == MH_OK && MH_EnableHook(gcp) == MH_OK;
    if (gpcp && MH_CreateHook(gpcp, (void*)&h_getphyscursorpos, (void**)&o_getphyscursorpos) == MH_OK) MH_EnableHook(gpcp);
    logf("cursor hooks %s", cur ? "on" : "FAILED (the lobby may still follow the cursor under the panel)");
    HMODULE xi = GetModuleHandleW(L"xinput1_3.dll");                 // (the pad kept from the lobby: h_xinput_get)
    void* xg = xi ? (void*)GetProcAddress(xi, "XInputGetState") : nullptr;
    bool pad = xg && MH_CreateHook(xg, (void*)&h_xinput_get, (void**)&o_xinput_get) == MH_OK && MH_EnableHook(xg) == MH_OK;
    logf("pad hook %s", pad ? "on" : "FAILED (MCC's lobby may also act on the pad under the panel)");
    return ok;
}
