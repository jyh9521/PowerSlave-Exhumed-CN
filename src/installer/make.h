// Makes the translated files from the player's own game files. No disk access here.
#pragma once
#include <functional>
#include <map>
#include <string>
#include <vector>

typedef std::vector<unsigned char> Bytes;
typedef std::map<std::string, Bytes> Files;

struct Image {
    int width = 0, height = 0, channels = 0;  // 3 or 4 channels of 8 bits
    Bytes data;
    unsigned char* at(int x, int y) { return data.data() + (size_t(y) * width + x) * channels; }
    const unsigned char* at(int x, int y) const { return data.data() + (size_t(y) * width + x) * channels; }
};

bool readPng(const Bytes& file, Image& out);
Bytes writePng(const Image& image, bool filter);
Image enlarge(const Image& image, int width, int height, bool smooth);

// Packages of the game are zip files whose entries are not compressed.
struct Entry { std::string name; unsigned long long at; unsigned size; };
bool listZip(const Bytes& end, unsigned long long size, const std::function<bool(unsigned long long, size_t, Bytes&)>& read, std::vector<Entry>& out);
bool readZip(const Bytes& file, Files& out);
Bytes writeZip(const Files& files);

bool undelta(const Bytes& original, const Bytes& delta, Bytes& out);

// parts: what tools/build_installer.py has prepared. game: the entries of the game package that they need.
bool makeText(const Files& parts, const Files& game, Bytes& out);
bool makeRamses(const Files& parts, const Files& game, Bytes& out);

// Draws the subtitles into a movie and encodes the picture again. The sound is copied.
bool makeMovie(const Files& parts, const std::string& name, const Bytes& original, Bytes& out, const std::function<void(double)>& progress);
