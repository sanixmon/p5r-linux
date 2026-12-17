// Host CLI helper: opens a P5R .nsp/.xci in place via GameImage, dumps exefs/ (main, sdk, main.npdm)
// for `python -m recomp`, and extracts Maxwell shader blocks via p5r::extract_shaders without extracting the 15 GB RomFS.
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#include "nxgame.h"
#include "p5r_shaders.h"

namespace fs = std::filesystem;

static std::string base_name(const std::string& p) {
    size_t s = p.find_last_of("/\\");
    return s == std::string::npos ? p : p.substr(s + 1);
}

int main(int argc, char** argv) {
    if (argc < 4) {
        std::fprintf(stderr, "Usage: %s <out_dir> <prod.keys> [title.keys] <game.nsp|xci>\n", argv[0]);
        return 2;
    }
    fs::path out = argv[1];
    std::vector<nxi::InputFile> in;
    for (int i = 2; i < argc; i++) {
        int fd = ::open(argv[i], O_RDONLY);
        if (fd < 0) {
            std::fprintf(stderr, "cannot open %s\n", argv[i]);
            return 2;
        }
        in.push_back({base_name(argv[i]), fd});
    }
    std::string err;
    auto g = nxi::GameImage::open(in, 0, err);
    if (!g) {
        std::fprintf(stderr, "GameImage::open failed: %s\n", err.c_str());
        return 1;
    }
    std::printf("Opened title %016llx: %zu RomFS files, %zu ExeFS files\n",
                (unsigned long long)g->title_id(), g->file_count(), g->exefs().size());
    fs::create_directories(out / "exefs");
    fs::create_directories(out / "analysis");
    for (const auto& [name, data] : g->exefs()) {
        fs::path dst = out / "exefs" / name;
        std::ofstream f(dst, std::ios::binary);
        f.write(reinterpret_cast<const char*>(data.data()), std::streamsize(data.size()));
        std::printf("  wrote exefs/%s (%zu bytes)\n", name.c_str(), data.size());
        if (name == "main.npdm") {
            std::ofstream f2(out / "analysis" / "main.npdm", std::ios::binary);
            f2.write(reinterpret_cast<const char*>(data.data()), std::streamsize(data.size()));
        }
    }
    if (auto it = g->exefs().find("main"); it != g->exefs().end() && it->second.size() >= 0x48) {
        std::printf("  main build-id: ");
        for (int i = 0x40; i < 0x48; i++) std::printf("%02X", it->second[size_t(i)]);
        std::printf("\n");
    }
    fs::path sh_out = out / "shaders_extracted";
    fs::create_directories(sh_out);
    long blocks = p5r::extract_shaders(
        *g, sh_out.string(),
        [](int done, int total) {
            if (done == total || done % 5 == 0)
                std::printf("  shaders: %d/%d\n", done, total), std::fflush(stdout);
        },
        err);
    if (blocks < 0) {
        std::fprintf(stderr, "extract_shaders failed: %s\n", err.c_str());
        return 1;
    }
    std::printf("Done: extracted %ld unique shader blocks into %s\n", blocks, sh_out.c_str());
    return 0;
}
