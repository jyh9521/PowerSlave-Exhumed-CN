#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <windowsx.h>
#include <objidl.h>
#include <shellapi.h>
#include <shlobj.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <memory>
#include <mutex>
#include <thread>
#pragma warning(push, 3)
namespace Gdiplus { using std::max; using std::min; }
#include <gdiplus.h>
#pragma warning(pop)
#include "core.h"
#include "resource.h"
#include "version.h"

#define WM_LOOKED (WM_APP + 1)    // wParam: number of the question, lParam: State
#define WM_PROGRESS (WM_APP + 2)  // wParam: percent
#define WM_FINISHED (WM_APP + 3)  // lParam: Result*, to be deleted
#define TIMER_FIRE 1
#define TIMER_LOOK 2

using namespace Gdiplus;
using std::wstring;

static const wchar_t kTitle[] = L"" TITLE_TEXT;
static const wchar_t kBlog[] = L"https://blog.blfy.cc/";
static const wchar_t kBilibili[] = L"https://space.bilibili.com/10119";
static Payload g_payload;
static HFONT g_path;
static HBITMAP g_panel, g_frames[FRAMES];
static std::unique_ptr<Bitmap> g_stone, g_red;
static double g_scale = 1;  // pixels of the window per pixel in resource.h
static int g_frame;
static bool g_moving = true;
static std::unique_ptr<PrivateFontCollection> g_fonts;

static std::mutex g_lock;       // guards g_file and g_step, which the other thread writes
static wstring g_file, g_step;
static std::atomic<int> g_question;
static int g_percent = -1;      // -1: nothing is running
static wstring g_status;
static State g_state = State::NoGame;
static int g_automatic;         // the action to go on with after the restart with more rights
static bool g_raised;

struct Box { int x, y, w, h; };
static Box scaled(Box b) {
    const auto s = [](int v) { return static_cast<int>(v * g_scale + 0.5); };
    return {s(b.x), s(b.y), s(b.w), s(b.h)};
}

static std::vector<unsigned char> resource(int id) {
    HRSRC r = FindResourceW(nullptr, MAKEINTRESOURCEW(id), RT_RCDATA);
    auto p = static_cast<const unsigned char*>(LockResource(LoadResource(nullptr, r)));
    return std::vector<unsigned char>(p, p + SizeofResource(nullptr, r));
}

static wstring folder(HWND w) {
    wchar_t b[1024];
    GetDlgItemTextW(w, IDC_FOLDER, b, 1024);
    wstring s = b;
    s.erase(std::remove(s.begin(), s.end(), L'"'), s.end());
    while (!s.empty() && (s.back() == L'\\' || s.back() == L'/' || s.back() == L' ')) s.pop_back();
    while (!s.empty() && s.front() == L' ') s.erase(0, 1);
    return s;
}

static std::unique_ptr<Bitmap> scaledPicture(int id, int w, int h) {
    const auto data = resource(id);
    HGLOBAL memory = GlobalAlloc(GMEM_MOVEABLE, data.size());
    if (!memory) return nullptr;
    memcpy(GlobalLock(memory), data.data(), data.size());
    GlobalUnlock(memory);
    IStream* stream = nullptr;
    if (FAILED(CreateStreamOnHGlobal(memory, TRUE, &stream))) return nullptr;
    auto page = std::make_unique<Bitmap>(w, h, PixelFormat32bppRGB);
    {
        Bitmap source(stream);
        Graphics g(page.get());
        g.SetInterpolationMode(InterpolationModeHighQualityBicubic);
        g.SetPixelOffsetMode(PixelOffsetModeHighQuality);
        ImageAttributes edge;
        edge.SetWrapMode(WrapModeTileFlipXY);
        g.DrawImage(&source, Rect(0, 0, w, h), 0, 0, source.GetWidth(), source.GetHeight(), UnitPixel, &edge);
    }
    stream->Release();
    return page;
}

// A picture from the resources in the size it needs.
static HBITMAP picture(int id, Box size) {
    HBITMAP out = nullptr;
    if (const auto page = scaledPicture(id, size.w, size.h)) page->GetHBITMAP(Color(0, 0, 0), &out);
    return out;
}

static void paintScene(HDC to, int x, int y) {
    const Box b = scaled({R_SCENE});
    if (!g_frames[g_frame]) g_frames[g_frame] = picture(IDR_FRAME + g_frame, b);
    HDC from = CreateCompatibleDC(to);
    HGDIOBJ old = SelectObject(from, g_frames[g_frame]);
    BitBlt(to, x, y, b.w, b.h, from, 0, 0, SRCCOPY);
    SelectObject(from, old);
    DeleteDC(from);
}

static void paintPanel(HDC to, int x, int y) {  // x, y: where the window begins, seen from `to`
    const Box b = scaled({R_WINDOW}), s = scaled({R_SCENE});
    HDC from = CreateCompatibleDC(to);
    HGDIOBJ old = SelectObject(from, g_panel);
    BitBlt(to, x, y + s.h, b.w, b.h - s.h, from, 0, s.h, SRCCOPY);
    SelectObject(from, old);
    DeleteDC(from);
}

static const Color kInk(16, 9, 8), kGold(255, 196, 78), kGoldLight(255, 236, 160), kCream(250, 226, 178), kOff(150, 112, 82);

// Letters with a hard shadow to the lower right, like those of the game. Returns the place they take.
static RectF write(Graphics& g, const wstring& text, RectF at, REAL size, Color color, bool middle) {
    FontFamily family;
    int found = 0;
    if (g_fonts) g_fonts->GetFamilies(1, &family, &found);
    StringFormat format;
    format.SetLineAlignment(StringAlignmentCenter);
    format.SetAlignment(middle ? StringAlignmentCenter : StringAlignmentNear);
    if (middle) format.SetFormatFlags(StringFormatFlagsNoWrap);
    GraphicsPath path;
    path.AddString(text.c_str(), -1, found ? &family : FontFamily::GenericSerif(), FontStyleRegular, size, at, &format);
    SolidBrush dark(kInk), brush(color);
    Pen around(kInk, size * 0.1f);
    around.SetLineJoin(LineJoinRound);
    const REAL off = size * 0.09f;
    g.TranslateTransform(off, off);
    g.FillPath(&dark, &path);
    g.TranslateTransform(-off, -off);
    g.DrawPath(&around, &path);
    g.FillPath(&brush, &path);
    RectF place;
    path.GetBounds(&place);
    return place;
}

static wstring caption(HWND item) {
    wchar_t text[64];
    GetWindowTextW(item, text, 64);
    const wstring s = text;
    return s.substr(0, s.find(L"(&"));  // the letter for the keyboard is not drawn
}

// The edges of a block of stone: light above and left, dark below and right, or the other way round.
static void bevel(Graphics& g, REAL x, REAL y, REAL r, REAL b, REAL t, bool raised, int strength) {
    const PointF above[] = {{x, y}, {r, y}, {r - t, y + t}, {x + t, y + t}, {x + t, b - t}, {x, b}};
    const PointF below[] = {{r, b}, {x, b}, {x + t, b - t}, {r - t, b - t}, {r - t, y + t}, {r, y}};
    SolidBrush light(Color(static_cast<BYTE>(strength), 255, 226, 190)), dark(Color(static_cast<BYTE>((std::min)(255, strength * 2)), 10, 4, 2));
    g.FillPolygon(raised ? &light : &dark, above, 6);
    g.FillPolygon(raised ? &dark : &light, below, 6);
}

static void drawButton(Graphics& g, const DRAWITEMSTRUCT& d, REAL width, REAL height) {
    const REAL s = static_cast<REAL>(g_scale), rim = 3 * s;
    const bool off = (d.itemState & ODS_DISABLED) != 0, down = (d.itemState & ODS_SELECTED) != 0, focus = (d.itemState & ODS_FOCUS) != 0;
    const bool main = d.CtlID == IDC_INSTALL && !off;
    SolidBrush ink(kInk);
    g.FillRectangle(&ink, 0.0f, 0.0f, width, height);
    const REAL x = rim, y = rim, r = width - rim, b = height - rim;
    if (Bitmap* stone = main ? g_red.get() : g_stone.get()) {
        const REAL from = static_cast<REAL>((d.CtlID * 37) % 120) * s;  // another part of the stone for every button
        g.DrawImage(stone, RectF(x, y, r - x, b - y), from, 0, r - x, b - y, UnitPixel);
    }
    if (off || down) {
        SolidBrush shade(Color(off ? 120 : 60, 20, 8, 4));
        g.FillRectangle(&shade, x, y, r - x, b - y);
    }
    bevel(g, x, y, r, b, 3 * s, !down, off ? 34 : 88);
    if (focus && !off) {
        Pen gold(kGold, 1.5f * s);
        g.DrawRectangle(&gold, 1.5f * s, 1.5f * s, width - 3 * s, height - 3 * s);
    }
    const REAL move = down ? 1.5f * s : 0;
    write(g, caption(d.hwndItem), RectF(move, move, width, height), (d.CtlID == IDC_BROWSE ? 17 : 19) * s, off ? kOff : main || focus ? kGoldLight : kGold, true);
}

// A small sign and a name, underlined like a link.
static void drawLink(Graphics& g, const DRAWITEMSTRUCT& d, REAL width, REAL height) {
    const REAL s = static_cast<REAL>(g_scale), x = 2 * s, y = height / 2 - 9 * s;
    const bool lit = (d.itemState & (ODS_FOCUS | ODS_SELECTED)) != 0;
    const Color color = lit ? kGoldLight : kGold;
    for (int pass = 0; pass < 2; ++pass) {
        const Color c = pass ? color : kInk;
        Pen line(c, (pass ? 1.7f : 4.2f) * s);
        line.SetLineJoin(LineJoinRound);
        line.SetStartCap(LineCapRound);
        line.SetEndCap(LineCapRound);
        if (d.CtlID == IDC_BLOG) {  // a house
            const PointF roof[] = {{x + 1 * s, y + 9 * s}, {x + 9 * s, y + 2 * s}, {x + 17 * s, y + 9 * s}};
            const PointF wall[] = {{x + 4 * s, y + 8 * s}, {x + 4 * s, y + 16.5f * s}, {x + 14 * s, y + 16.5f * s}, {x + 14 * s, y + 8 * s}};
            g.DrawLines(&line, wall, 4);
            g.DrawLines(&line, roof, 3);
            g.DrawLine(&line, x + 9 * s, y + 16 * s, x + 9 * s, y + 12 * s);
        } else {  // a television with a picture that plays
            g.DrawRectangle(&line, x + 1 * s, y + 5 * s, 16 * s, 11.5f * s);
            g.DrawLine(&line, x + 5 * s, y + 1.5f * s, x + 7.5f * s, y + 4.5f * s);
            g.DrawLine(&line, x + 13 * s, y + 1.5f * s, x + 10.5f * s, y + 4.5f * s);
            const PointF play[] = {{x + 7.4f * s, y + 8 * s}, {x + 11.6f * s, y + 10.8f * s}, {x + 7.4f * s, y + 13.6f * s}};
            SolidBrush fill(c);
            g.FillPolygon(&fill, play, 3);
        }
    }
    const REAL left = x + 24 * s;
    const RectF name = write(g, caption(d.hwndItem), RectF(left, 0, width - left, height), 15.5f * s, color, false);
    Pen under(color, s);
    if (d.itemState & ODS_FOCUS) under.SetDashStyle(DashStyleDash);
    g.DrawLine(&under, name.X, height - 3 * s, name.GetRight(), height - 3 * s);
}

// The state of things, and while something is running a red bar like the one for health.
static void drawStatus(Graphics& g, REAL width, REAL height) {
    const REAL s = static_cast<REAL>(g_scale);
    if (g_percent < 0) {
        write(g, g_status, RectF(0, 0, width, height), 17 * s, kCream, false);
        return;
    }
    write(g, g_status, RectF(0, 0, width - 60 * s, 30 * s), 16 * s, kCream, false);
    write(g, std::to_wstring(g_percent) + L"%", RectF(width - 70 * s, 0, 70 * s, 30 * s), 16 * s, kGold, true);
    const REAL x = 3 * s, y = 34 * s, r = width - 3 * s, b = 56 * s, t = 3 * s, at = x + t + (r - x - 2 * t) * g_percent / 100;
    SolidBrush ink(kInk), empty(Color(44, 20, 14));
    g.FillRectangle(&ink, x - t, y - t, r - x + 2 * t, b - y + 2 * t);
    g.FillRectangle(&empty, x, y, r - x, b - y);
    if (at > x + t + 1) {
        LinearGradientBrush red(PointF(0, y + t - 1), PointF(0, b - t + 1), Color(255, 96, 60), Color(120, 0, 0));
        const Color colors[] = {Color(255, 120, 80), Color(226, 22, 12), Color(110, 0, 0)};
        const REAL stops[] = {0, 0.4f, 1};
        red.SetInterpolationColors(colors, stops, 3);
        g.FillRectangle(&red, x + t, y + t, at - x - t, b - y - 2 * t);
        Pen glow(kGoldLight, 1.5f * s);
        g.DrawLine(&glow, at, y + t, at, b - t);
    }
    bevel(g, x, y, r, b, t, false, 100);
}

static void paintItem(HWND w, const DRAWITEMSTRUCT& d) {
    const int width = d.rcItem.right, height = d.rcItem.bottom;
    HDC memory = CreateCompatibleDC(d.hDC);
    HBITMAP bitmap = CreateCompatibleBitmap(d.hDC, width, height);
    HGDIOBJ old = SelectObject(memory, bitmap);
    RECT place;
    GetWindowRect(d.hwndItem, &place);
    MapWindowPoints(nullptr, w, reinterpret_cast<POINT*>(&place), 2);
    paintPanel(memory, -place.left, -place.top);
    {
        Graphics g(memory);
        g.SetSmoothingMode(SmoothingModeAntiAlias);
        const REAL x = static_cast<REAL>(width), y = static_cast<REAL>(height);
        if (d.CtlID == IDC_STATUS) drawStatus(g, x, y);
        else if (d.CtlID == IDC_BLOG || d.CtlID == IDC_BILIBILI) drawLink(g, d, x, y);
        else drawButton(g, d, x, y);
    }
    BitBlt(d.hDC, 0, 0, width, height, memory, 0, 0, SRCCOPY);
    SelectObject(memory, old);
    DeleteObject(bitmap);
    DeleteDC(memory);
}

static HFONT font(const wchar_t* name, int pixels) {
    return CreateFontW(-static_cast<int>(pixels * g_scale + 0.5), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, name);
}

static void arrange(HWND w) {
    HDC screen = GetDC(nullptr);
    g_scale = GetDeviceCaps(screen, LOGPIXELSX) / 96.0;
    ReleaseDC(nullptr, screen);
    RECT area;
    SystemParametersInfoW(SPI_GETWORKAREA, 0, &area, 0);
    const Box whole{R_WINDOW};
    const int frame = GetSystemMetrics(SM_CYCAPTION) + 24;
    g_scale = (std::min)({g_scale, (area.right - area.left - 24.0) / whole.w, (area.bottom - area.top - double(frame)) / whole.h});
    const Box b = scaled(whole);
    RECT r{0, 0, b.w, b.h};
    AdjustWindowRectEx(&r, static_cast<DWORD>(GetWindowLongW(w, GWL_STYLE)), FALSE, static_cast<DWORD>(GetWindowLongW(w, GWL_EXSTYLE)));
    const int cx = r.right - r.left, cy = r.bottom - r.top;
    SetWindowPos(w, nullptr, (area.left + area.right - cx) / 2, (area.top + area.bottom - cy) / 2, cx, cy, SWP_NOZORDER);
    const struct { int id; Box box; } places[] = {{IDC_FOLDER, {R_FOLDER}}, {IDC_BROWSE, {R_BROWSE}}, {IDC_STATUS, {R_STATUS}},
                                                 {IDC_INSTALL, {R_INSTALL}}, {IDC_REMOVE, {R_REMOVE}}, {IDC_BLOG, {R_BLOG}}, {IDC_BILIBILI, {R_BILIBILI}}, {IDCANCEL, {R_CLOSE}}};
    for (const auto& p : places) {
        const Box at = scaled(p.box);
        const int down = p.id == IDC_FOLDER ? scaled({0, 2, 0, 0}).y : 0;  // the path stands in the middle of its box
        MoveWindow(GetDlgItem(w, p.id), at.x, at.y + down, at.w, at.h - down, FALSE);
    }
}

static void setStatus(HWND w, const wstring& text) {
    g_status = text;
    SetDlgItemTextW(w, IDC_STATUS, text.c_str());  // for screen readers
    InvalidateRect(GetDlgItem(w, IDC_STATUS), nullptr, FALSE);
}

static void enable(HWND w, int id, bool on) {
    HWND item = GetDlgItem(w, id);
    if (!on && GetFocus() == item) SetFocus(GetDlgItem(w, IDC_FOLDER));
    EnableWindow(item, on);
}

static void showState(HWND w) {
    const bool idle = g_percent < 0;
    const bool ours = g_state == State::Installed || g_state == State::Partial || g_state == State::Other;
    SetDlgItemTextW(w, IDC_INSTALL, g_state == State::Installed || g_state == State::Partial ? L"修复(&I)" : g_state == State::Other ? L"更新(&I)" : L"安装汉化(&I)");
    enable(w, IDC_INSTALL, idle && (ours || g_state == State::Ready));
    enable(w, IDC_REMOVE, idle && (ours || g_state == State::Unsupported));
    enable(w, IDC_FOLDER, idle);
    enable(w, IDC_BROWSE, idle);
    enable(w, IDCANCEL, idle);
}

// Looks at the folder on another thread, since a slow disk may take a while. Only the last question counts.
static void look(HWND w) {
    const int question = ++g_question;
    const wstring game = folder(w);
    g_state = State::NoGame;
    setStatus(w, L"正在查看游戏目录……");
    showState(w);
    std::thread([w, question, game] {
        wstring file;
        const State s = inspect(game, g_payload, &file);
        {
            std::lock_guard<std::mutex> hold(g_lock);
            if (question != g_question) return;
            g_file = file;
        }
        PostMessageW(w, WM_LOOKED, question, static_cast<LPARAM>(s));
    }).detach();
}

static bool restartWithRights(HWND w, bool add) {
    wchar_t self[MAX_PATH * 2];
    GetModuleFileNameW(nullptr, self, MAX_PATH * 2);
    const wstring arguments = wstring(add ? L"/install" : L"/remove") + L" \"" + folder(w) + L"\"";
    SHELLEXECUTEINFOW e{sizeof e};
    e.hwnd = w;
    e.lpVerb = L"runas";
    e.lpFile = self;
    e.lpParameters = arguments.c_str();
    e.nShow = SW_SHOWNORMAL;
    return ShellExecuteExW(&e) != FALSE;
}

static bool g_adding;

static void apply(HWND w, bool add) {
    if (g_percent >= 0) return;
    g_adding = add;
    g_percent = 0;
    setStatus(w, add ? L"正在安装" : L"正在还原");
    showState(w);
    const wstring game = folder(w);
    std::thread([w, add, game] {
        const Progress progress = [w](int percent, const wchar_t* step) {
            {
                std::lock_guard<std::mutex> hold(g_lock);
                g_step = step;
            }
            PostMessageW(w, WM_PROGRESS, percent, 0);
        };
        auto r = std::make_unique<Result>(Result{false, {}});
        try {
            *r = add ? install(game, g_payload, progress) : uninstall(game, g_payload, progress);
        } catch (const std::exception&) {
            *r = {false, L"内存不足，请关掉一些程序再试"};
        }
        PostMessageW(w, WM_FINISHED, 0, reinterpret_cast<LPARAM>(r.release()));
    }).detach();
}

static void finished(HWND w, const Result& r) {
    g_percent = -1;
    if (r.needsRights && !g_raised) {
        if (restartWithRights(w, g_adding)) { EndDialog(w, 0); return; }
        look(w);
        MessageBoxW(w, L"没有得到管理员权限，没有改动任何文件", kTitle, MB_ICONWARNING);
        return;
    }
    look(w);
    MessageBoxW(w, r.text.c_str(), kTitle, r.ok ? MB_ICONINFORMATION : MB_ICONWARNING);
}

static void browse(HWND w) {
    IFileOpenDialog* d = nullptr;
    if (FAILED(CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&d)))) return;
    d->SetOptions(FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM);
    d->SetTitle(L"选择《力之奴仆：重见天日》的安装目录");
    IShellItem* item = nullptr;
    wchar_t* path = nullptr;
    if (SUCCEEDED(d->Show(w)) && SUCCEEDED(d->GetResult(&item)) && SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &path)))
        SetDlgItemTextW(w, IDC_FOLDER, path);
    CoTaskMemFree(path);
    if (item) item->Release();
    d->Release();
}

static void openPage(HWND w, const wchar_t* page) {
    if (!g_raised) {
        ShellExecuteW(w, L"open", page, nullptr, nullptr, SW_SHOWNORMAL);
        return;
    }
    // Explorer passes the address on, so that the browser does not get the rights of this program.
    wchar_t explorer[MAX_PATH + 16];
    GetWindowsDirectoryW(explorer, MAX_PATH);
    wcscat_s(explorer, L"\\explorer.exe");
    ShellExecuteW(w, L"open", explorer, page, nullptr, SW_SHOWNORMAL);
}

static wstring g_start;  // the folder from the command line

static INT_PTR CALLBACK window(HWND w, UINT message, WPARAM wp, LPARAM lp) {
    switch (message) {
    case WM_INITDIALOG: {
        HICON icon = LoadIconW(GetModuleHandleW(nullptr), MAKEINTRESOURCEW(IDI_APP));
        SendMessageW(w, WM_SETICON, ICON_BIG, reinterpret_cast<LPARAM>(icon));
        SendMessageW(w, WM_SETICON, ICON_SMALL, reinterpret_cast<LPARAM>(icon));
        arrange(w);
        g_panel = picture(IDR_PANEL, scaled({R_WINDOW}));
        g_stone = scaledPicture(IDR_STONE, scaled({0, 0, 320, 0}).w, scaled({0, 0, 100, 0}).w);
        g_red = scaledPicture(IDR_RED, scaled({0, 0, 320, 0}).w, scaled({0, 0, 100, 0}).w);
        g_path = font(L"Microsoft YaHei UI", 14);
        SendDlgItemMessageW(w, IDC_FOLDER, WM_SETFONT, reinterpret_cast<WPARAM>(g_path), FALSE);
        SetDlgItemTextW(w, IDC_FOLDER, (g_start.empty() ? findGame() : g_start).c_str());
        KillTimer(w, TIMER_LOOK);
        look(w);
        BOOL animate = TRUE;
        SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, &animate, 0);
        g_moving = animate != FALSE;
        if (g_moving) SetTimer(w, TIMER_FIRE, 110, nullptr);
        SetFocus(GetDlgItem(w, IDC_BROWSE));
        return FALSE;
    }
    case WM_ERASEBKGND: {
        HDC to = reinterpret_cast<HDC>(wp);
        paintScene(to, 0, 0);
        paintPanel(to, 0, 0);
        SetWindowLongPtrW(w, DWLP_MSGRESULT, 1);
        return TRUE;
    }
    case WM_TIMER:
        if (wp == TIMER_LOOK) {
            KillTimer(w, TIMER_LOOK);
            look(w);
        } else if (!IsIconic(w)) {
            g_frame = (g_frame + 1) % FRAMES;
            HDC to = GetDC(w);
            paintScene(to, 0, 0);
            ReleaseDC(w, to);
        }
        return TRUE;
    case WM_CTLCOLORSTATIC:  // the text box while it is locked
    case WM_CTLCOLOREDIT: {
        static HBRUSH paper = CreateSolidBrush(RGB(38, 22, 16));
        SetTextColor(reinterpret_cast<HDC>(wp), message == WM_CTLCOLOREDIT ? RGB(250, 226, 178) : RGB(170, 140, 108));
        SetBkColor(reinterpret_cast<HDC>(wp), RGB(38, 22, 16));
        return reinterpret_cast<INT_PTR>(paper);
    }
    case WM_SETCURSOR:
        if (reinterpret_cast<HWND>(wp) != GetDlgItem(w, IDC_BLOG) && reinterpret_cast<HWND>(wp) != GetDlgItem(w, IDC_BILIBILI)) break;
        SetCursor(LoadCursorW(nullptr, IDC_HAND));
        SetWindowLongPtrW(w, DWLP_MSGRESULT, TRUE);
        return TRUE;
    case WM_DRAWITEM:
        paintItem(w, *reinterpret_cast<const DRAWITEMSTRUCT*>(lp));
        return TRUE;
    case WM_LOOKED: {
        if (static_cast<int>(wp) != g_question) return TRUE;
        g_state = static_cast<State>(lp);
        wstring file;
        {
            std::lock_guard<std::mutex> hold(g_lock);
            file = g_file;
        }
        setStatus(w, describe(g_state, file));
        showState(w);
        if (IsWindowEnabled(GetDlgItem(w, IDC_INSTALL)) && g_state != State::Installed) SetFocus(GetDlgItem(w, IDC_INSTALL));
        if (const int id = g_automatic) {
            g_automatic = 0;
            apply(w, id == IDC_INSTALL);
        }
        return TRUE;
    }
    case WM_PROGRESS:
        if (g_percent < 0) return TRUE;
        g_percent = static_cast<int>(wp);
        {
            std::lock_guard<std::mutex> hold(g_lock);
            if (g_status != g_step) g_status = g_step;
        }
        InvalidateRect(GetDlgItem(w, IDC_STATUS), nullptr, FALSE);
        return TRUE;
    case WM_FINISHED: {
        const std::unique_ptr<Result> r(reinterpret_cast<Result*>(lp));
        finished(w, *r);
        return TRUE;
    }
    case WM_COMMAND:
        switch (LOWORD(wp)) {
        case IDOK: {  // Enter presses the button that has the focus
            const int id = GetDlgCtrlID(GetFocus());
            if (id == IDC_BROWSE || id == IDC_INSTALL || id == IDC_REMOVE || id == IDC_BLOG || id == IDC_BILIBILI || id == IDCANCEL) SendMessageW(GetFocus(), BM_CLICK, 0, 0);
            return TRUE;
        }
        case IDC_FOLDER:
            if (HIWORD(wp) == EN_CHANGE) SetTimer(w, TIMER_LOOK, 300, nullptr);
            return TRUE;
        case IDC_BROWSE:
            browse(w);
            return TRUE;
        case IDC_BLOG:
        case IDC_BILIBILI:
            openPage(w, LOWORD(wp) == IDC_BLOG ? kBlog : kBilibili);
            return TRUE;
        case IDC_INSTALL:
        case IDC_REMOVE:
            apply(w, LOWORD(wp) == IDC_INSTALL);
            return TRUE;
        case IDCANCEL:
            if (g_percent < 0) EndDialog(w, 0);  // not in the middle of writing
            return TRUE;
        }
        break;
    case WM_DESTROY:
        ++g_question;
        KillTimer(w, TIMER_FIRE);
        DeleteObject(g_path);
        DeleteObject(g_panel);
        for (HBITMAP b : g_frames) DeleteObject(b);
        break;
    }
    return FALSE;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int) {
    SetDllDirectoryW(L"");
    if (FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED))) return 1;
    int count = 0;
    wchar_t** arguments = CommandLineToArgvW(GetCommandLineW(), &count);
    for (int i = 1; arguments && i < count; ++i) {
        const wstring a = arguments[i];
        if (a == L"/install") g_automatic = IDC_INSTALL;
        else if (a == L"/remove") g_automatic = IDC_REMOVE;
        else if (a[0] != L'/') g_start = a;
    }
    LocalFree(arguments);
    g_raised = g_automatic != 0;
    if (!readPayload(resource(IDR_PARTS), g_payload)) return 1;
    ULONG_PTR drawing = 0;
    GdiplusStartupInput input;
    if (GdiplusStartup(&drawing, &input, nullptr) != Ok) return 1;
    auto face = resource(IDR_FONT);
    g_fonts = std::make_unique<PrivateFontCollection>();
    g_fonts->AddMemoryFont(face.data(), static_cast<int>(face.size()));
    DialogBoxParamW(instance, MAKEINTRESOURCEW(IDD_MAIN), nullptr, window, 0);
    g_fonts.reset();
    g_stone.reset();
    g_red.reset();
    GdiplusShutdown(drawing);
    CoUninitialize();
    return 0;
}
