// Runs one action of the installer without its window.
// usage: installer_cli inspect|install|uninstall GAME PARTS [STOP_AT]
//        installer_cli make GAME PARTS FOLDER
#include <cstdio>
#include <fstream>
#include <iterator>
#include <windows.h>
#include "../src/installer/core.h"

int wmain(int argc, wchar_t** argv) {
    if (argc < 4) return 2;
    SetConsoleOutputCP(CP_UTF8);
    const std::wstring action = argv[1], game = argv[2];
    std::ifstream f(argv[3], std::ios::binary);
    Payload payload;
    if (!readPayload(Bytes(std::istreambuf_iterator<char>(f), {}), payload)) return 3;
    if (action == L"make") return argc > 4 && make(game, payload, argv[4]) ? 0 : 1;
    g_stopAt = argc > 4 ? _wtoi(argv[4]) : 0;
    std::wstring text;
    int code;
    if (action == L"inspect") {
        std::wstring file;
        const State s = inspect(game, payload, &file);
        text = describe(s, file);
        code = 10 + static_cast<int>(s);
    } else {
        const Result r = action == L"install" ? install(game, payload) : uninstall(game, payload);
        text = r.text;
        code = r.ok ? 0 : 1;
    }
    char out[4096];
    WideCharToMultiByte(CP_UTF8, 0, text.c_str(), -1, out, sizeof out, nullptr, nullptr);
    puts(out);
    return code;
}
