#include "make.h"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <sstream>
#include <zlib.h>

using std::string;
typedef unsigned long long u64;

namespace {

unsigned little(const unsigned char* p, int n) { unsigned v = 0; while (n--) v = v << 8 | p[n]; return v; }
void little(Bytes& to, unsigned v, int n) { while (n--) { to.push_back(v & 255); v >>= 8; } }
unsigned big(const unsigned char* p) { return unsigned(p[0]) << 24 | p[1] << 16 | p[2] << 8 | p[3]; }
void big(Bytes& to, unsigned v) { for (int s = 24; s >= 0; s -= 8) to.push_back(v >> s & 255); }

int paeth(int a, int b, int c) {
    const int p = a + b - c, x = abs(p - a), y = abs(p - b), z = abs(p - c);
    return x <= y && x <= z ? a : y <= z ? b : c;
}

int predict(int kind, int left, int up, int corner) {
    switch (kind) {
    case 1: return left;
    case 2: return up;
    case 3: return (left + up) / 2;
    case 4: return paeth(left, up, corner);
    }
    return 0;
}

unsigned char clip(int v) { return static_cast<unsigned char>(v < 0 ? 0 : v > 255 ? 255 : v); }

const Bytes* find(const Files& files, const string& name) {
    const auto f = files.find(name);
    return f == files.end() ? nullptr : &f->second;
}

}  // namespace

// ---- PNG, only what the game and this project use: 8 bits, RGB or RGBA, not interlaced

bool readPng(const Bytes& file, Image& out) {
    static const unsigned char kHead[8] = {0x89, 'P', 'N', 'G', 13, 10, 26, 10};
    if (file.size() < 33 || memcmp(file.data(), kHead, 8)) return false;
    Bytes packed;
    for (size_t at = 8; at + 12 <= file.size();) {
        const size_t n = big(&file[at]);
        if (n > file.size() - at - 12) return false;
        const unsigned char *kind = &file[at + 4], *data = kind + 4;
        if (!memcmp(kind, "IHDR", 4)) {
            if (n != 13 || data[8] != 8 || (data[9] != 2 && data[9] != 6) || data[12]) return false;
            out.width = static_cast<int>(big(data));
            out.height = static_cast<int>(big(data + 4));
            out.channels = data[9] == 6 ? 4 : 3;
        } else if (!memcmp(kind, "IDAT", 4)) packed.insert(packed.end(), data, data + n);
        at += n + 12;
    }
    if (out.width < 1 || out.height < 1 || out.width > 8192 || out.height > 8192) return false;
    const size_t row = size_t(out.width) * out.channels;
    Bytes raw((row + 1) * out.height);
    uLongf size = static_cast<uLongf>(raw.size());
    if (uncompress(raw.data(), &size, packed.data(), static_cast<uLong>(packed.size())) != Z_OK || size != raw.size()) return false;
    out.data.assign(row * out.height, 0);
    const size_t c = out.channels;
    for (int y = 0; y < out.height; ++y) {
        const unsigned char* from = &raw[(row + 1) * y];
        unsigned char *to = &out.data[row * y], *up = y ? to - row : nullptr;
        const int kind = *from++;
        if (kind > 4) return false;
        for (size_t i = 0; i < row; ++i)
            to[i] = static_cast<unsigned char>(from[i] + predict(kind, i >= c ? to[i - c] : 0, up ? up[i] : 0, up && i >= c ? up[i - c] : 0));
    }
    return true;
}

Bytes writePng(const Image& image, bool filter) {
    const size_t row = size_t(image.width) * image.channels, c = image.channels;
    Bytes raw((row + 1) * image.height), line(row);
    for (int y = 0; y < image.height; ++y) {
        const unsigned char *from = &image.data[row * y], *up = y ? from - row : nullptr;
        unsigned char* to = &raw[(row + 1) * y];
        if (!filter) { memcpy(to + 1, from, row); continue; }
        long best = -1;
        for (int kind = 0; kind < 5; ++kind) {
            long sum = 0;
            for (size_t i = 0; i < row; ++i) {
                line[i] = static_cast<unsigned char>(from[i] - predict(kind, i >= c ? from[i - c] : 0, up ? up[i] : 0, up && i >= c ? up[i - c] : 0));
                sum += abs(static_cast<signed char>(line[i]));
            }
            if (best >= 0 && sum >= best) continue;
            best = sum;
            *to = static_cast<unsigned char>(kind);
            memcpy(to + 1, line.data(), row);
        }
    }
    uLongf size = compressBound(static_cast<uLong>(raw.size()));
    Bytes packed(size), out = {0x89, 'P', 'N', 'G', 13, 10, 26, 10};
    compress2(packed.data(), &size, raw.data(), static_cast<uLong>(raw.size()), 9);
    packed.resize(size);
    const auto chunk = [&](const char* kind, const Bytes& data) {
        big(out, static_cast<unsigned>(data.size()));
        const size_t from = out.size();
        out.insert(out.end(), kind, kind + 4);
        out.insert(out.end(), data.begin(), data.end());
        big(out, crc32(0, &out[from], static_cast<uInt>(out.size() - from)));
    };
    Bytes head;
    big(head, image.width);
    big(head, image.height);
    for (int v : {8, image.channels == 4 ? 6 : 2, 0, 0, 0}) head.push_back(static_cast<unsigned char>(v));
    chunk("IHDR", head);
    chunk("IDAT", packed);
    chunk("IEND", {});
    return out;
}

// The same results as Pillow, which tools/fonts.py uses: nearest, or bicubic on premultiplied colours.
Image enlarge(const Image& image, int width, int height, bool smooth) {
    Image out;
    out.width = width; out.height = height; out.channels = 4;
    out.data.resize(size_t(width) * height * 4);
    if (!smooth) {
        for (int y = 0; y < height; ++y)
            for (int x = 0; x < width; ++x)
                memcpy(out.at(x, y), image.at(static_cast<int>((x + .5) * image.width / width), static_cast<int>((y + .5) * image.height / height)), 4);
        return out;
    }
    Image from = image;
    for (size_t i = 0; i < from.data.size(); i += 4)
        for (int c = 0; c < 3; ++c) {
            const unsigned t = from.data[i + c] * from.data[i + 3] + 128;
            from.data[i + c] = static_cast<unsigned char>(((t >> 8) + t) >> 8);
        }
    const auto pass = [](const Image& in, int size, bool across) {
        Image to;
        to.width = across ? size : in.width;
        to.height = across ? in.height : size;
        to.channels = 4;
        to.data.resize(size_t(to.width) * to.height * 4);
        const int old = across ? in.width : in.height;
        const double scale = double(old) / size;
        for (int i = 0; i < size; ++i) {
            const double centre = (i + .5) * scale;
            const int low = (std::max)(0, static_cast<int>(centre - 2 + .5)), high = (std::min)(old, static_cast<int>(centre + 2 + .5));
            double weight[8], sum = 0;
            int fixed[8];
            for (int k = low; k < high; ++k) {
                const double x = fabs(k - centre + .5);
                weight[k - low] = x < 1 ? (1.5 * x - 2.5) * x * x + 1 : x < 2 ? ((-.5 * x + 2.5) * x - 4) * x + 2 : 0;
                sum += weight[k - low];
            }
            for (int k = 0; k < high - low; ++k) {
                const double w = weight[k] / sum * (1 << 22);
                fixed[k] = static_cast<int>(w < 0 ? w - .5 : w + .5);
            }
            for (int j = 0; j < (across ? to.height : to.width); ++j)
                for (int c = 0; c < 4; ++c) {
                    int v = 1 << 21;
                    for (int k = low; k < high; ++k) v += (across ? in.at(k, j) : in.at(j, k))[c] * fixed[k - low];
                    (across ? to.at(i, j) : to.at(j, i))[c] = clip(v >> 22);
                }
        }
        return to;
    };
    out = pass(pass(from, width, true), height, false);
    for (size_t i = 0; i < out.data.size(); i += 4) {
        const int a = out.data[i + 3];
        if (a && a != 255) for (int c = 0; c < 3; ++c) out.data[i + c] = clip(255 * out.data[i + c] / a);
    }
    return out;
}

// ---- zip

bool listZip(const Bytes& end, u64 size, const std::function<bool(u64, size_t, Bytes&)>& read, std::vector<Entry>& out) {
    if (end.size() < 22) return false;
    size_t at = end.size() - 21;
    while (at-- && memcmp(&end[at], "PK\5\6", 4)) {}
    if (at >= end.size()) return false;
    const unsigned count = little(&end[at + 10], 2), length = little(&end[at + 12], 4), from = little(&end[at + 16], 4);
    Bytes list;
    if (u64(from) + length > size || !read(from, length, list)) return false;
    size_t p = 0;
    for (unsigned i = 0; i < count; ++i) {
        if (p + 46 > list.size() || memcmp(&list[p], "PK\1\2", 4)) return false;
        const unsigned method = little(&list[p + 10], 2), packed = little(&list[p + 20], 4), full = little(&list[p + 24], 4);
        const unsigned name = little(&list[p + 28], 2), extra = little(&list[p + 30], 2), note = little(&list[p + 32], 2);
        if (p + 46 + name > list.size()) return false;
        if (!method && packed == full) out.push_back({string(list.begin() + p + 46, list.begin() + p + 46 + name), little(&list[p + 42], 4), full});
        p += 46 + name + extra + note;
    }
    return true;
}

bool readZip(const Bytes& file, Files& out) {
    const auto read = [&](u64 at, size_t n, Bytes& to) {
        if (at > file.size() || n > file.size() - at) return false;
        to.assign(file.begin() + static_cast<size_t>(at), file.begin() + static_cast<size_t>(at) + n);
        return true;
    };
    std::vector<Entry> entries;
    if (!listZip(file, file.size(), read, entries)) return false;
    for (const Entry& e : entries) {
        Bytes head;
        if (!read(e.at, 30, head) || !read(e.at + 30 + little(&head[26], 2) + little(&head[28], 2), e.size, out[e.name])) return false;
    }
    return true;
}

Bytes writeZip(const Files& files) {
    Bytes out, list;
    for (const auto& f : files) {
        const unsigned at = static_cast<unsigned>(out.size()), size = static_cast<unsigned>(f.second.size());
        Bytes same;  // what both headers share
        little(same, 0, 4);  // flags, not compressed
        little(same, 0, 2);
        little(same, (2026 - 1980) << 9 | 1 << 5 | 1, 2);
        little(same, crc32(0, f.second.data(), size), 4);
        little(same, size, 4);
        little(same, size, 4);
        little(same, static_cast<unsigned>(f.first.size()), 2);
        little(same, 0, 2);
        for (Bytes* to : {&out, &list}) {
            const bool local = to == &out;
            for (char c : {'P', 'K', local ? '\3' : '\1', local ? '\4' : '\2'}) to->push_back(static_cast<unsigned char>(c));
            if (!local) little(*to, 20, 2);
            little(*to, 20, 2);
            to->insert(to->end(), same.begin(), same.end());
            if (!local) { little(*to, 0, 4); little(*to, 0, 2); little(*to, 0, 4); little(*to, at, 4); }
            to->insert(to->end(), f.first.begin(), f.first.end());
        }
        out.insert(out.end(), f.second.begin(), f.second.end());
    }
    const unsigned at = static_cast<unsigned>(out.size()), count = static_cast<unsigned>(files.size());
    out.insert(out.end(), list.begin(), list.end());
    for (char c : {'P', 'K', '\5', '\6'}) out.push_back(static_cast<unsigned char>(c));
    little(out, 0, 4);
    little(out, count, 2);
    little(out, count, 2);
    little(out, static_cast<unsigned>(list.size()), 4);
    little(out, at, 4);
    little(out, 0, 2);
    return out;
}

// Records of three numbers (place in the original, bytes to copy, new bytes that follow) and the new bytes.
bool undelta(const Bytes& original, const Bytes& delta, Bytes& out) {
    out.clear();
    for (size_t p = 0; p < delta.size();) {
        if (delta.size() - p < 12) return false;
        const size_t from = little(&delta[p], 4), copy = little(&delta[p + 4], 4), fresh = little(&delta[p + 8], 4);
        p += 12;
        if (from > original.size() || copy > original.size() - from || fresh > delta.size() - p) return false;
        out.insert(out.end(), original.begin() + from, original.begin() + from + copy);
        out.insert(out.end(), delta.begin() + p, delta.begin() + p + fresh);
        p += fresh;
    }
    return true;
}

// ---- the two packages

static bool patched(const Files& parts, const Files& game, const string& name, Files& out) {
    const Bytes *old = find(game, name), *delta = find(parts, name + ".delta");
    return old && delta && undelta(*old, *delta, out[name]);
}

// Our glyphs, with the Latin glyphs of the original put into the free places.
static bool font(const Files& parts, const Files& game, const string& name, bool smooth, Files& out) {
    const string path = "fonts/" + name;
    const Bytes *old = find(game, path + ".png"), *ours = find(parts, path + ".png"), *list = find(parts, path + ".latin"), *table = find(parts, path + ".kfont");
    Image from, sheet;
    if (!old || !ours || !list || !table || !readPng(*old, from) || !readPng(*ours, sheet) || from.channels != 4 || sheet.channels != 4) return false;
    std::istringstream rows(string(list->begin(), list->end()));
    int r, g, b, x, y, w, h, toX, toY, toW, toH;
    if (!(rows >> r >> g >> b)) return false;
    while (rows >> x >> y >> w >> h >> toX >> toY >> toW >> toH) {
        if (x < 0 || y < 0 || w < 1 || h < 1 || x + w > from.width || y + h > from.height || toX < 0 || toY < 0 || toX + toW > sheet.width || toY + toH > sheet.height) return false;
        Image part;
        part.width = w; part.height = h; part.channels = 4;
        for (int i = 0; i < h; ++i) part.data.insert(part.data.end(), from.at(x, y + i), from.at(x, y + i) + size_t(w) * 4);
        for (size_t i = 0; i < part.data.size(); i += 4)
            if (!part.data[i + 3]) { part.data[i] = clip(r); part.data[i + 1] = clip(g); part.data[i + 2] = clip(b); }
        part = enlarge(part, toW, toH, smooth);
        for (int i = 0; i < toH; ++i) memcpy(sheet.at(toX, toY + i), part.at(0, i), size_t(toW) * 4);
    }
    out[path + ".png"] = writePng(sheet, false);
    out[path + ".kfont"] = *table;
    return true;
}

bool makeText(const Files& parts, const Files& game, Bytes& out) {
    const string title = "gfx/title_backdrop.png";
    Files files;
    const Bytes *old = find(game, title), *ours = find(parts, title);
    Image picture, change;
    if (!patched(parts, game, "localization/loc_english.txt", files) || !font(parts, game, "bigfont", true, files) || !font(parts, game, "smallfont", false, files) ||
        !old || !ours || !readPng(*old, picture) || !readPng(*ours, change) || change.channels != 4 || change.width != picture.width || change.height != picture.height) return false;
    for (int y = 0; y < picture.height; ++y)
        for (int x = 0; x < picture.width; ++x)
            if (change.at(x, y)[3]) memcpy(picture.at(x, y), change.at(x, y), 3);
    files[title] = writePng(picture, true);
    out = writeZip(files);
    return true;
}

bool makeRamses(const Files& parts, const Files& game, Bytes& out) {
    Files files;
    for (const char* map : {"scripts/map/TOMB_script.txt", "scripts/map/TOMBEND_script.txt"})
        if (!patched(parts, game, map, files)) return false;
    for (const auto& p : parts)
        if (!p.first.compare(0, 8, "sprites/")) files.insert(p);
    out = writeZip(files);
    return true;
}
