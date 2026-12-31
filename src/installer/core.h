// Installing and removing the translation. No window code here, so tests can drive it.
#pragma once
#include <functional>
#include <string>
#include "make.h"

struct Payload {
    std::string version;
    Files parts;
    std::map<std::string, std::string> entries;                 // inside the game package: SHA-256
    struct Movie { std::string name, original, made; };         // SHA-256 before and after
    std::vector<Movie> movies;
    std::vector<std::pair<std::string, std::string>> packages;  // file in mods, SHA-256
};

bool readPayload(const Bytes& file, Payload& out);

enum class State {
    NoGame,       // the folder does not hold the game
    Ready,        // supported original files
    Installed,    // this version is installed
    Partial,      // some files are ours, others are originals, for example after a file check in Steam
    Other,        // another version of the translation
    Unsupported,  // a file that is neither original nor ours
};

struct Result { bool ok; std::wstring text; bool needsRights = false; };
using Progress = std::function<void(int percent, const wchar_t* step)>;

State inspect(const std::wstring& game, const Payload& payload, std::wstring* file = nullptr);
std::wstring describe(State state, const std::wstring& file);
Result install(const std::wstring& game, const Payload& payload, const Progress& progress = {});
Result uninstall(const std::wstring& game, const Payload& payload, const Progress& progress = {});
bool make(const std::wstring& game, const Payload& payload, const std::wstring& folder);  // for the build: only makes the files
std::wstring findGame();

extern int g_stopAt;  // tests: end the process before the n-th change to the disk
