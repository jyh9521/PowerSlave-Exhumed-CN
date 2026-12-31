// Subtitles for the movies: Theora in, Theora out. Stretches that begin with a key frame do not depend
// on each other, so every processor core works on one of them.
#include "make.h"
#include <algorithm>
#include <atomic>
#include <cstring>
#include <memory>
#include <sstream>
#include <thread>
#include <ogg/ogg.h>
#include <theora/theoradec.h>
#include <theora/theoraenc.h>

namespace {

const int kStrip = 96, kStretch = 64, kQuality = 50, kSpeed = 1;

typedef std::vector<Bytes> Packets;

struct Page { size_t at, head, body; int serial; ogg_int64_t frames; };  // frames: how many are complete after this page, below 0 in the headers

struct Line {  // a subtitle, ready to be laid over the lower edge of the picture
    int first, last;
    Bytes y, ya, u, v, ca;
};

struct Headers {
    th_info info;
    th_comment comment;
    th_setup_info* setup = nullptr;
    Headers() { th_info_init(&info); th_comment_init(&comment); }
    ~Headers() { th_setup_free(setup); th_comment_clear(&comment); th_info_clear(&info); }
    Headers(const Headers&) = delete;
};

ogg_packet packet(Bytes& data, long long number) {
    ogg_packet p{};
    static unsigned char none;
    p.packet = data.empty() ? &none : data.data();
    p.bytes = static_cast<long>(data.size());
    p.packetno = number;
    return p;
}

bool readMovie(const Bytes& file, std::vector<Page>& pages, Packets& packets, int& serial) {
    ogg_sync_state sync;
    ogg_stream_state stream;
    ogg_sync_init(&sync);
    memcpy(ogg_sync_buffer(&sync, static_cast<long>(file.size())), file.data(), file.size());
    ogg_sync_wrote(&sync, static_cast<long>(file.size()));
    bool found = false, good = true;
    size_t at = 0;
    ogg_page page;
    int r;
    while (good && (r = ogg_sync_pageout(&sync, &page)) != 0) {
        if (r < 0) { good = false; break; }
        Page p{at, size_t(page.header_len), size_t(page.body_len), ogg_page_serialno(&page), -3};
        at += p.head + p.body;
        if (!found && ogg_page_bos(&page) && page.body_len > 7 && !memcmp(page.body, "\x80theora", 7)) {
            found = true;
            serial = p.serial;
            ogg_stream_init(&stream, serial);
        }
        if (found && p.serial == serial) {
            ogg_packet one;
            good = !ogg_stream_pagein(&stream, &page);
            while (good && (r = ogg_stream_packetout(&stream, &one)) != 0) {
                if (r < 0) { good = false; break; }
                packets.emplace_back(one.packet, one.packet + one.bytes);
                p.frames = static_cast<ogg_int64_t>(packets.size()) - 3;
            }
        }
        pages.push_back(p);
    }
    if (found) ogg_stream_clear(&stream);
    ogg_sync_clear(&sync);
    return found && good && at == file.size() && packets.size() > 3;
}

bool readLines(const Files& parts, const std::string& name, std::vector<Line>& out) {
    const auto list = parts.find("movies/" + name + ".txt"), sheet = parts.find("movies/" + name + ".png");
    Image image;
    if (list == parts.end() || sheet == parts.end() || !readPng(sheet->second, image) || image.channels != 4) return false;
    std::istringstream rows(std::string(list->second.begin(), list->second.end()));
    Line l;
    for (int top = 0; rows >> l.first >> l.last; top += kStrip) {
        if (top + kStrip > image.height || image.width % 2) return false;
        l.y.clear(); l.ya.clear(); l.u.clear(); l.v.clear(); l.ca.clear();
        for (int y = 0; y < kStrip; ++y)
            for (int x = 0; x < image.width; ++x) {
                const unsigned char* p = image.at(x, top + y);
                l.y.push_back(static_cast<unsigned char>(16 + ((66 * p[0] + 129 * p[1] + 25 * p[2] + 128) >> 8)));
                l.ya.push_back(p[3]);
            }
        for (int y = 0; y < kStrip; y += 2)
            for (int x = 0; x < image.width; x += 2) {
                int r = 0, g = 0, b = 0, a = 0;
                for (int i = 0; i < 4; ++i) {
                    const unsigned char* p = image.at(x + i % 2, top + y + i / 2);
                    r += p[0] * p[3]; g += p[1] * p[3]; b += p[2] * p[3]; a += p[3];
                }
                if (a) { r /= a; g /= a; b /= a; }
                l.u.push_back(static_cast<unsigned char>((-38 * r - 74 * g + 112 * b + 128 * 257) >> 8));
                l.v.push_back(static_cast<unsigned char>((112 * r - 94 * g - 18 * b + 128 * 257) >> 8));
                l.ca.push_back(static_cast<unsigned char>((a + 2) / 4));
            }
        out.push_back(l);
    }
    return !out.empty();
}

void lay(const Bytes& colour, const Bytes& cover, const th_img_plane& from, Bytes& to, int left, int top, int width) {
    for (size_t i = 0; i < cover.size(); ++i) {
        const int a = cover[i];
        if (!a) continue;
        unsigned char& p = to[(top + i / width) * from.width + left + i % width];
        p = static_cast<unsigned char>((p * (255 - a) + colour[i] * a + 127) / 255);
    }
}

bool stretch(const Headers& in, const th_info& info, Packets& source, int from, int to, const std::vector<Line>& lines, Packets& out,
             std::vector<ogg_int64_t>& places, const std::function<void()>& tick) {
    std::unique_ptr<th_dec_ctx, void (*)(th_dec_ctx*)> decoder(th_decode_alloc(&in.info, in.setup), th_decode_free);
    std::unique_ptr<th_enc_ctx, void (*)(th_enc_ctx*)> encoder(th_encode_alloc(&info), th_encode_free);
    if (!decoder || !encoder) return false;
    int speed = kSpeed;
    ogg_uint32_t apart = kStretch;
    th_encode_ctl(encoder.get(), TH_ENCCTL_SET_KEYFRAME_FREQUENCY_FORCE, &apart, sizeof apart);
    th_encode_ctl(encoder.get(), TH_ENCCTL_SET_SPLEVEL, &speed, sizeof speed);
    th_comment none;
    th_comment_init(&none);
    ogg_packet p;
    while (th_encode_flushheader(encoder.get(), &none, &p) > 0) {}
    th_comment_clear(&none);
    const int width = static_cast<int>(info.pic_width);
    Bytes planes[3];
    for (int n = from; n < to; ++n) {
        p = packet(source[n + 3], n);
        const int r = th_decode_packetin(decoder.get(), &p, nullptr);
        th_ycbcr_buffer picture;
        if ((r && r != TH_DUPFRAME) || th_decode_ycbcr_out(decoder.get(), picture)) return false;
        for (int i = 0; i < 3; ++i) {  // our own copy: the decoder still needs the picture without the subtitle
            planes[i].resize(size_t(picture[i].width) * picture[i].height);
            for (int y = 0; y < picture[i].height; ++y)
                memcpy(&planes[i][size_t(y) * picture[i].width], picture[i].data + ptrdiff_t(y) * picture[i].stride, picture[i].width);
        }
        for (const Line& l : lines)
            if (n >= l.first && n < l.last) {
                const int left = static_cast<int>(info.pic_x), top = static_cast<int>(info.pic_y + info.pic_height) - kStrip;
                lay(l.y, l.ya, picture[0], planes[0], left, top, width);
                lay(l.u, l.ca, picture[1], planes[1], left / 2, top / 2, width / 2);
                lay(l.v, l.ca, picture[2], planes[2], left / 2, top / 2, width / 2);
            }
        for (int i = 0; i < 3; ++i) { picture[i].data = planes[i].data(); picture[i].stride = picture[i].width; }
        if (th_encode_ycbcr_in(encoder.get(), picture)) return false;
        while (th_encode_packetout(encoder.get(), n + 1 == to, &p) > 0) {
            out.emplace_back(p.packet, p.packet + p.bytes);
            places.push_back(p.granulepos + (ogg_int64_t(from) << info.keyframe_granule_shift));
        }
        tick();
    }
    return static_cast<int>(out.size()) == to - from;
}

}  // namespace

bool makeMovie(const Files& parts, const std::string& name, const Bytes& original, Bytes& out, const std::function<void(double)>& progress) {
    std::vector<Page> pages;
    std::vector<Line> lines;
    Packets source;
    int serial = 0;
    if (!readLines(parts, name, lines) || !readMovie(original, pages, source, serial)) return false;
    Headers in;
    for (int i = 0; i < 3; ++i) {
        ogg_packet p = packet(source[i], i);
        p.b_o_s = !i;
        if (th_decode_headerin(&in.info, &in.comment, &in.setup, &p) <= 0) return false;
    }
    th_info info = in.info;  // the same picture size, rate and colours
    if (info.pixel_fmt != TH_PF_420 || info.pic_x % 2 || info.pic_y % 2 || info.pic_height % 2 ||
        lines[0].y.size() != size_t(info.pic_width) * kStrip || info.pic_height < unsigned(kStrip)) return false;
    info.target_bitrate = 0;
    info.quality = kQuality;
    info.keyframe_granule_shift = 6;

    const int frames = static_cast<int>(source.size()) - 3;
    std::vector<int> starts;
    for (int n = 0; n < frames; ++n) {
        ogg_packet p = packet(source[n + 3], n);
        if (starts.empty() || (n - starts.back() >= kStretch && p.bytes && th_packet_iskeyframe(&p) == 1)) starts.push_back(n);
    }
    const size_t count = starts.size();
    starts.push_back(frames);
    std::vector<Packets> made(count);
    std::vector<std::vector<ogg_int64_t>> places(count);
    std::atomic<size_t> next{0};
    std::atomic<int> done{0};
    std::atomic<bool> good{true};
    std::vector<std::thread> workers;
    for (unsigned i = (std::min)(16u, (std::max)(1u, std::thread::hardware_concurrency())); i--;)
        workers.emplace_back([&] {
            try {
                for (size_t k; good && (k = next++) < count;)
                    if (!stretch(in, info, source, starts[k], starts[k + 1], lines, made[k], places[k], [&] { ++done; })) good = false;
            } catch (const std::exception&) { good = false; }
        });
    while (good && done < frames) {
        progress(double(done) / frames);
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    for (std::thread& t : workers) t.join();
    if (!good) return false;

    // Put the new packets where the old ones were, so that sound and picture stay as close together in the file.
    out.clear();
    ogg_stream_state stream;
    ogg_stream_init(&stream, serial);
    const auto flush = [&] {
        ogg_page page;
        while (ogg_stream_flush(&stream, &page)) {
            out.insert(out.end(), page.header, page.header + page.header_len);
            out.insert(out.end(), page.body, page.body + page.body_len);
        }
    };
    Packets heads;
    {
        std::unique_ptr<th_enc_ctx, void (*)(th_enc_ctx*)> encoder(th_encode_alloc(&info), th_encode_free);
        ogg_packet p;
        while (encoder && th_encode_flushheader(encoder.get(), &in.comment, &p) > 0) heads.emplace_back(p.packet, p.packet + p.bytes);
    }
    good = heads.size() == 3;
    int sent = -3;
    size_t k = 0;
    for (const Page& page : pages) {
        if (!good) break;
        if (page.serial != serial) { out.insert(out.end(), original.begin() + page.at, original.begin() + page.at + page.head + page.body); continue; }
        for (; sent < page.frames; ++sent) {
            if (sent >= 0 && sent == starts[k + 1]) ++k;
            ogg_packet p = packet(sent < 0 ? heads[sent + 3] : made[k][sent - starts[k]], sent + 3);
            p.b_o_s = sent == -3;
            p.e_o_s = sent + 1 == frames;
            p.granulepos = sent < 0 ? 0 : places[k][sent - starts[k]];
            ogg_stream_packetin(&stream, &p);
        }
        if (page.frames > -3) flush();
    }
    ogg_stream_clear(&stream);
    progress(1);
    return good && sent == frames;
}
