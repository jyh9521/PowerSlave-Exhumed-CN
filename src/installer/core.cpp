#define WIN32_LEAN_AND_MEAN
#include "core.h"
#include <windows.h>
#include <bcrypt.h>
#include <tlhelp32.h>
#include <algorithm>
#include <cstring>

using std::string;
using std::wstring;
typedef unsigned long long u64;

int g_stopAt = 0;

namespace {

const wchar_t kPackage[] = L"\\PowerslaveEX.kpf";
const wchar_t kGame[] = L"anubis_Shipping";  // how the name of the program begins
const wchar_t kMovies[] = L"\\movies\\";
const wchar_t kOriginals[] = L"\\movies\\original";  // the same place as in tools/install.py
const wchar_t kMods[] = L"\\mods\\";
const wchar_t kNew[] = L".zh-tmp";

// Called before every change to the disk.
void step() { if (g_stopAt && !--g_stopAt) ExitProcess(99); }

wstring wide(const string& s) {
    const int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), nullptr, 0);
    wstring w(n, 0);
    if (n) MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), &w[0], n);
    return w;
}

bool exists(const wstring& p) {
    const DWORD a = GetFileAttributesW(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

wstring reason(const wstring& what, DWORD e = GetLastError()) {
    wchar_t* text = nullptr;
    FormatMessageW(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, nullptr, e, 0,
                   reinterpret_cast<wchar_t*>(&text), 0, nullptr);
    wstring r = what + L"（错误 " + std::to_wstring(e) + L"）\n" + (text ? text : L"");
    LocalFree(text);
    while (!r.empty() && (r.back() == L'\n' || r.back() == L'\r')) r.pop_back();
    return r;
}

struct File {
    HANDLE h;
    File(const wstring& p, bool write = false)
        : h(CreateFileW(p.c_str(), write ? GENERIC_WRITE : GENERIC_READ, write ? 0 : FILE_SHARE_READ, nullptr, write ? CREATE_ALWAYS : OPEN_EXISTING,
                        FILE_ATTRIBUTE_NORMAL, nullptr)) {}
    ~File() { if (h != INVALID_HANDLE_VALUE) CloseHandle(h); }
    File(const File&) = delete;
    File& operator=(const File&) = delete;
    explicit operator bool() const { return h != INVALID_HANDLE_VALUE; }
    u64 size() const { LARGE_INTEGER n{}; GetFileSizeEx(h, &n); return n.QuadPart; }
    bool read(u64 at, size_t n, Bytes& to) const {
        if (n > 0x10000000) { SetLastError(ERROR_INVALID_DATA); return false; }
        LARGE_INTEGER place;
        place.QuadPart = at;
        to.resize(n);
        DWORD done = 0;
        return SetFilePointerEx(h, place, nullptr, FILE_BEGIN) && ReadFile(h, to.data(), static_cast<DWORD>(n), &done, nullptr) && done == n;
    }
};

string shaOf(const Bytes& b) {
    unsigned char d[32];
    if (BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0, const_cast<PUCHAR>(b.data()), static_cast<ULONG>(b.size()), d, 32)) return {};
    string out;
    for (unsigned char c : d) { out += "0123456789abcdef"[c >> 4]; out += "0123456789abcdef"[c & 15]; }
    return out;
}

bool load(const wstring& path, Bytes& out) {
    File f(path);
    return f && f.read(0, static_cast<size_t>((std::min)(f.size(), ~0ull >> 33)), out);
}

string shaFile(const wstring& path) {
    Bytes b;
    return load(path, b) ? shaOf(b) : string();
}

bool store(const wstring& path, const Bytes& data) {
    const wstring staged = path + kNew;
    step();
    bool ok;
    {
        File f(staged, true);
        DWORD done = 0;
        ok = f && WriteFile(f.h, data.data(), static_cast<DWORD>(data.size()), &done, nullptr) && done == data.size() && FlushFileBuffers(f.h);
    }
    step();
    ok = ok && MoveFileExW(staged.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
    if (!ok) { const DWORD e = GetLastError(); DeleteFileW(staged.c_str()); SetLastError(e); }
    return ok;
}

bool remove(const wstring& path) {
    step();
    return DeleteFileW(path.c_str()) || GetLastError() == ERROR_FILE_NOT_FOUND || GetLastError() == ERROR_PATH_NOT_FOUND;
}

// Reads the entries of the game package that the translation is made from. `wrong`: they are not the supported ones.
bool readGame(const wstring& game, const Payload& payload, Files& out, bool& wrong) {
    wrong = false;
    File f(game + kPackage);
    if (!f) return false;
    const auto read = [&](u64 at, size_t n, Bytes& to) { return f.read(at, n, to); };
    const u64 size = f.size();
    const size_t tail = static_cast<size_t>((std::min)(size, 65557ull));
    Bytes end;
    std::vector<Entry> entries;
    if (!read(size - tail, tail, end)) return false;
    wrong = true;
    if (!listZip(end, size, read, entries)) return false;
    for (const Entry& e : entries) {
        const auto want = payload.entries.find(e.name);
        if (want == payload.entries.end()) continue;
        Bytes head, &data = out[e.name];
        if (!read(e.at, 30, head) || !read(e.at + 30 + (head[26] | head[27] << 8) + (head[28] | head[29] << 8), e.size, data) || shaOf(data) != want->second) return false;
    }
    wrong = out.size() != payload.entries.size();
    return !wrong;
}

enum class Found { Target, Original, Older, Unknown };

wstring movieFile(const Payload::Movie& m) { return wide(m.name) + L"-en.ogv"; }
wstring live(const wstring& game, const Payload::Movie& m) { return game + kMovies + movieFile(m); }
wstring kept(const wstring& game, const Payload::Movie& m) { return game + kOriginals + L"\\" + movieFile(m); }

// Older: not the original, but a good original is kept beside it.
Found look(const wstring& game, const Payload::Movie& m) {
    const string now = shaFile(live(game, m));
    if (now == m.original) return Found::Original;
    const bool safe = shaFile(kept(game, m)) == m.original;
    if (!now.empty() && now == m.made) return Found::Target;
    return safe ? Found::Older : Found::Unknown;
}

Found look(const wstring& game, const std::pair<string, string>& package) {
    const wstring path = game + kMods + wide(package.first);
    return !exists(path) ? Found::Original : shaFile(path) == package.second ? Found::Target : Found::Older;
}

// Half-written files of an interrupted run.
void sweep(const wstring& game, const Payload& payload) {
    for (const auto& p : payload.packages) DeleteFileW((game + kMods + wide(p.first) + kNew).c_str());
    for (const auto& m : payload.movies) {
        DeleteFileW((live(game, m) + kNew).c_str());
        DeleteFileW((kept(game, m) + kNew).c_str());
    }
}

bool gameRunning() {
    HANDLE s = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (s == INVALID_HANDLE_VALUE) return false;
    PROCESSENTRY32W p{sizeof p};
    bool found = false;
    for (BOOL ok = Process32FirstW(s, &p); ok && !found; ok = Process32NextW(s, &p)) found = !_wcsnicmp(p.szExeFile, kGame, wcslen(kGame));
    CloseHandle(s);
    return found;
}

bool mayWrite(const wstring& folder) {
    HANDLE h = CreateFileW((folder + L"\\_zh_cn.probe").c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_FLAG_DELETE_ON_CLOSE, nullptr);
    if (h == INVALID_HANDLE_VALUE) return GetLastError() != ERROR_ACCESS_DENIED;
    CloseHandle(h);
    return true;
}

wstring registry(HKEY root, const wchar_t* key, const wchar_t* value) {
    wchar_t b[MAX_PATH * 2];
    DWORD size = sizeof b;
    return RegGetValueW(root, key, value, RRF_RT_REG_SZ, nullptr, b, &size) ? wstring() : b;
}

const wchar_t* movieStep(const string& name) {
    return name == "intro" ? L"正在给开场动画加字幕，这一步比较久" : name == "goodend" ? L"正在给结局动画加字幕（1/2）" : L"正在给结局动画加字幕（2/2）";
}

}  // namespace

bool readPayload(const Bytes& file, Payload& out) {
    out = Payload();
    if (!readZip(file, out.parts)) return false;
    const Bytes& list = out.parts["list.txt"];
    std::vector<string> row(1);
    for (unsigned char c : list) {
        if (c == '\t') row.emplace_back();
        else if (c != '\n') row.back() += static_cast<char>(c);
        else {
            if (row[0] == "version" && row.size() == 2) out.version = row[1];
            else if (row[0] == "entry" && row.size() == 3) out.entries[row[1]] = row[2];
            else if (row[0] == "movie" && row.size() == 4) out.movies.push_back({row[1], row[2], row[3]});
            else if (row[0] == "package" && row.size() == 3) out.packages.emplace_back(row[1], row[2]);
            else return false;
            row.assign(1, string());
        }
    }
    return !out.version.empty() && out.movies.size() == 3 && out.packages.size() == 2;
}

State inspect(const wstring& game, const Payload& payload, wstring* file) {
    if (game.empty() || !exists(game + kPackage)) return State::NoGame;
    const auto unsupported = [&](const wstring& name) { if (file) *file = name; return State::Unsupported; };
    Files entries;
    bool wrong;
    if (!readGame(game, payload, entries, wrong)) return unsupported(kPackage + 1);
    size_t ours = 0, original = 0, older = 0;
    const auto count = [&](Found f) { ++(f == Found::Target ? ours : f == Found::Original ? original : older); };
    for (const auto& m : payload.movies) {
        const Found f = look(game, m);
        if (f == Found::Unknown) return unsupported(L"movies\\" + movieFile(m));
        count(f);
    }
    for (const auto& p : payload.packages) count(look(game, p));
    return older ? State::Other : !original ? State::Installed : ours ? State::Partial : State::Ready;
}

wstring describe(State state, const wstring& file) {
    switch (state) {
    case State::NoGame: return L"这个目录里没有找到游戏，请点“更改”选择游戏的安装目录";
    case State::Ready: return L"找到游戏了，可以安装";
    case State::Installed: return L"汉化已经装好，从 Steam 启动游戏就行，语言保持 English";
    case State::Partial: return L"有一部分汉化文件被还原了，点“修复”补上";
    case State::Other: return L"装的是其他版本的汉化，点“更新”换成这一版";
    case State::Unsupported: return file + L" 不是支持的版本。请先在 Steam 里验证游戏文件完整性，再来安装";
    }
    return {};
}

Result install(const wstring& game, const Payload& payload, const Progress& progress) {
    const auto tell = [&](int percent, const wchar_t* what) { if (progress) progress(percent, what); };
    if (!exists(game + kPackage)) return {false, describe(State::NoGame, {})};
    if (gameRunning()) return {false, L"游戏正在运行，请先退出"};
    if (!mayWrite(game) || !mayWrite(game + L"\\movies")) return {false, L"没有写入游戏目录的权限", true};

    // Look at everything and make every file before the first change.
    tell(0, L"正在核对游戏文件");
    Files entries;
    bool wrong;
    if (!readGame(game, payload, entries, wrong))
        return {false, wrong ? describe(State::Unsupported, kPackage + 1) + L"\n没有改动任何文件" : reason(L"无法读取 PowerslaveEX.kpf") + L"\n没有改动任何文件"};
    std::vector<Found> found;
    for (const auto& m : payload.movies) {
        found.push_back(look(game, m));
        if (found.back() == Found::Unknown) return {false, describe(State::Unsupported, L"movies\\" + movieFile(m)) + L"\n没有改动任何文件"};
    }
    ULARGE_INTEGER space{};
    if (GetDiskFreeSpaceExW(game.c_str(), &space, nullptr, nullptr) && space.QuadPart < 100ull << 20) return {false, L"磁盘空间不足，请至少留出 100 MB"};
    const wchar_t* broken = L"安装程序已损坏，请重新下载。没有改动任何文件";
    tell(2, L"正在生成文字、字体和标题画面");
    std::vector<Bytes> packages(2);
    for (size_t i = 0; i < 2; ++i)
        if (look(game, payload.packages[i]) != Found::Target &&
            (!(i ? makeRamses : makeText)(payload.parts, entries, packages[i]) || shaOf(packages[i]) != payload.packages[i].second)) return {false, broken};
    entries.clear();
    std::vector<Bytes> originals(payload.movies.size()), movies(payload.movies.size());
    u64 total = 0, done = 0;
    for (size_t i = 0; i < movies.size(); ++i) {
        if (found[i] == Found::Target) continue;
        const auto& m = payload.movies[i];
        if (!load(found[i] == Found::Original ? live(game, m) : kept(game, m), originals[i]) || shaOf(originals[i]) != m.original)
            return {false, reason(L"无法读取 " + movieFile(m)) + L"\n没有改动任何文件"};
        total += originals[i].size();
    }
    for (size_t i = 0; i < movies.size(); ++i) {
        if (found[i] == Found::Target) continue;
        const auto& m = payload.movies[i];
        const bool ok = makeMovie(payload.parts, m.name, originals[i], movies[i], [&](double part) {
            tell(8 + static_cast<int>(84 * (done + part * originals[i].size()) / total), movieStep(m.name));
        });
        if (!ok || shaOf(movies[i]) != m.made) return {false, L"生成 " + movieFile(m) + L" 时出错。没有改动任何文件"};
        done += originals[i].size();
    }

    tell(92, L"正在备份原版动画");
    sweep(game, payload);
    CreateDirectoryW((game + kOriginals).c_str(), nullptr);
    for (size_t i = 0; i < movies.size(); ++i) {
        if (found[i] != Found::Original) continue;
        const wstring path = kept(game, payload.movies[i]);
        if (shaFile(path) == payload.movies[i].original) continue;
        if (!store(path, originals[i]) || shaFile(path) != payload.movies[i].original)
            return {false, reason(L"无法备份 " + movieFile(payload.movies[i])) + L"\n游戏文件没有改动"};
    }
    const wchar_t* undo = L"\n可以重新安装，也可以点“恢复原版”还原已经写入的部分";
    tell(94, L"正在写入汉化文件");
    CreateDirectoryW((game + L"\\mods").c_str(), nullptr);
    for (size_t i = 0; i < packages.size(); ++i)
        if (!packages[i].empty() && !store(game + kMods + wide(payload.packages[i].first), packages[i]))
            return {false, reason(L"无法写入 " + wide(payload.packages[i].first)) + undo};
    for (size_t i = 0; i < movies.size(); ++i)
        if (!movies[i].empty() && !store(live(game, payload.movies[i]), movies[i])) return {false, reason(L"无法写入 " + movieFile(payload.movies[i])) + undo};
    tell(97, L"正在检查写入结果");
    if (inspect(game, payload) != State::Installed) return {false, wstring(L"写入后校验失败") + undo};
    tell(100, L"完成");
    return {true, L"安装完成，从 Steam 启动游戏就行\n游戏语言请保持 English"};
}

Result uninstall(const wstring& game, const Payload& payload, const Progress& progress) {
    const auto tell = [&](int percent, const wchar_t* what) { if (progress) progress(percent, what); };
    if (!exists(game + kPackage)) return {false, describe(State::NoGame, {})};
    if (gameRunning()) return {false, L"游戏正在运行，请先退出"};
    if (!mayWrite(game) || !mayWrite(game + L"\\movies")) return {false, L"没有写入游戏目录的权限", true};
    tell(10, L"正在恢复原版文件");
    sweep(game, payload);
    for (const auto& p : payload.packages) {
        const wstring path = game + kMods + wide(p.first);
        if (!remove(path)) return {false, reason(L"无法删除 " + wide(p.first))};
    }
    wstring lost;
    for (size_t i = 0; i < payload.movies.size(); ++i) {
        const auto& m = payload.movies[i];
        tell(20 + static_cast<int>(25 * i), L"正在恢复原版文件");
        if (shaFile(live(game, m)) != m.original) {
            Bytes b;
            if (!load(kept(game, m), b) || shaOf(b) != m.original) { lost += L"\n" + movieFile(m); continue; }
            if (!store(live(game, m), b) || shaFile(live(game, m)) != m.original) return {false, reason(L"无法还原 " + movieFile(m)) + L"\n备份还在，可以再试一次"};
        }
        remove(kept(game, m));
    }
    RemoveDirectoryW((game + kOriginals).c_str());  // stays when something else is in it
    if (!lost.empty()) return {false, L"文字已经恢复，但是这些动画的备份不见了，请在 Steam 里验证游戏文件完整性：" + lost};
    tell(100, L"完成");
    return {true, L"已经恢复原版"};
}

bool make(const wstring& game, const Payload& payload, const wstring& folder) {
    Files entries;
    bool wrong;
    Bytes b, source;
    for (const wchar_t* sub : {L"", L"\\mods", L"\\movies"}) CreateDirectoryW((folder + sub).c_str(), nullptr);
    if (!readGame(game, payload, entries, wrong)) return false;
    for (size_t i = 0; i < 2; ++i)
        if (!(i ? makeRamses : makeText)(payload.parts, entries, b) || !store(folder + kMods + wide(payload.packages[i].first), b)) return false;
    for (const auto& m : payload.movies) {
        if ((!load(live(game, m), source) || shaOf(source) != m.original) && (!load(kept(game, m), source) || shaOf(source) != m.original)) return false;
        if (!makeMovie(payload.parts, m.name, source, b, [](double) {}) || !store(folder + kMovies + movieFile(m), b)) return false;
    }
    return true;
}

wstring findGame() {
    const wchar_t place[] = L"\\steamapps\\common\\PowerSlave Exhumed";
    std::vector<wstring> places;
    wstring steam = registry(HKEY_CURRENT_USER, L"Software\\Valve\\Steam", L"SteamPath");
    std::replace(steam.begin(), steam.end(), L'/', L'\\');
    if (steam.empty()) steam = registry(HKEY_LOCAL_MACHINE, L"SOFTWARE\\Valve\\Steam", L"InstallPath");
    if (!steam.empty()) {
        places.push_back(steam + place);
        Bytes b;
        if (load(steam + L"\\steamapps\\libraryfolders.vdf", b)) {
            const string text(b.begin(), b.end());
            for (size_t at = 0; (at = text.find("\"path\"", at)) != string::npos;) {
                const size_t from = text.find('"', at + 6), to = from == string::npos ? from : text.find('"', from + 1);
                if (to == string::npos) break;
                string p;
                for (size_t i = from + 1; i < to; ++i) { if (text[i] == '\\' && i + 1 < to) ++i; p += text[i]; }
                wstring library = wide(p);
                while (!library.empty() && library.back() == L'\\') library.pop_back();
                places.push_back(library + place);
                at = to;
            }
        }
    }
    for (const wstring& p : places) if (exists(p + kPackage)) return p;
    return {};
}
