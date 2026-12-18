# Persona 5 Royal for Linux x86_64 (`p5r-linux`)

A native **Linux x86_64** static-recompilation port of **Persona 5 Royal (Nintendo Switch, v1.0.0)** forked from [Brandon04Gonzalez/p5r-android](https://github.com/Brandon04Gonzalez/p5r-android) and built on the [SwitchGamesRecomp](https://github.com/BelmanteGu/SuperMarioWonderRecomp) runtime.

Instead of emulating the Nintendo Switch CPU at runtime, your legally dumped Switch executable (`main` + `sdk`) is statically recompiled ahead-of-time from AArch64 to native x86_64 C++20 (`-march=x86-64-v3`), its ~29,589 Maxwell shaders are translated offline to Vulkan SPIR-V, and game assets are streamed **in-place** directly from your `.nsp`/`.xci` without extracting 15 GB of RomFS.

> [!IMPORTANT]
> **No game files, keys, shaders, or recompiled code are included in this repository.**
> You must supply your own legally dumped copy of **Persona 5 Royal v1.0.0 (base game)** (`US 01005CA01580E000`, `EU 01004B10157F2000`, `JP 0100B880154FC000`, or `Asia 01006BB00C6F0000`) and your console's `prod.keys` (and `title.keys` if required). All generated files stay inside the gitignored `private/` directory.

Persona 5 Royal is © ATLUS / © SEGA. Nintendo Switch is a trademark of Nintendo. This is an unofficial fan project, not affiliated with or endorsed by ATLUS, SEGA, or Nintendo.

---

## Linux Desktop Features

### Core Engine & Graphics
- **In-Place NSP/XCI Streaming** (`tools/p5r_prep_cli.cpp` + `runtime/src/game_image.cpp`): Extracts only ExeFS + Maxwell shaders; streams RomFS on the fly via AES-CTR (saves ~15 GB disk space).
- **Linux VP9 Anime Cutscene Decoder** (`runtime/src/hle_movie.cpp`): Multi-threaded `libvpx` VP9 decoder converting planar YUV directly to tight NV12 for P5R's CRI Mana video playback (1080p30 opening & anime cutscenes).
- **Vulkan Present Pass** (`runtime/src/nvn/nvn_present.cpp`):
  - Aspect-ratio-preserving 16:9 letterboxing (Wayland/tiling WM friendly, e.g. `niri`, Hyprland, Sway) or live stretch toggle.
  - **AMD FSR 1.0** single-pass EASU + RCAS upscaling & sharpening (`NX_FSR=1`).
  - **1080p Sharp HUD** (`NX_HUD_1080=1`): Renders crisp 1080p UI/portraits over a fast 720p 3D scene (~2.3 ms overhead on Intel UHD 620).
  - **Hor+ Ultrawide** (`NX_ULTRAWIDE=1` / `21:9` / `32:9`): Widens 3D camera while keeping UI 16:9.
  - Built-in shader FPS counter overlay.
- **Intel UHD 620 & x86_64 Optimizations**:
  - Deferred render-pass clears (`NX_CLEARS_V2=1`), compute-skinning write-back elimination (`NX_EXP_NO_WB=1`), and safe asynchronous Vulkan pipeline compilation (`NX_ASYNC_PIPELINES=2`) with on-disk `VkPipelineCache`.
  - Hardware 4-stream **SSE4.2 CRC32** (`_mm_crc32_u64`) for texture/buffer upload verification (`runtime/src/nvn/nvn_sampler.cpp`).
  - Automatic 4x anisotropic filtering cap on integrated GPUs (16x preserved on discrete GPUs).
  - Adaptive **30–60 FPS** pacing (`fps_cap = 60` without slow-motion).
- **SDL3 Audio Latency & A/V Sync** (`runtime/src/platform_linux.cpp`): Hardware period + queued stream latency reporting with smooth A/V sync delay ring.

### Controls, Launcher & Mod Management
- **GTK4 / Libadwaita Desktop Launcher** (`tools/p5r-launcher.py`):
  - Persona 5 dark crimson theme with 1-click presets (*Balanced UHD 620*, *Max Performance*, *High 1080p*, *60 FPS Adaptive*).
  - Full graphics, display, upscaling, and language configuration synced with `private/p5r/config.ini`.
  - **LayeredFS Mod Manager**: Scans `private/p5r/mods/`, 1-click enable/disable (`_` prefix toggle), and `.zip` installer (supports Atmosphere `romfs/` layout).
  - **Save Backup & Restore**: 1-click `.tar.gz` archiving and restore for `private/p5r/user/`.
- **Interactive Control Mapper** (`p5r-launcher --controls`):
  - **Keyboard Mapper**: Rebind all 24 actions (Face/Combat, Shoulders/Triggers, D-Pad, Left Stick, Right Stick Camera) with Primary + Alt key slots and conflict detection.
  - **Gamepad Mapper**: Live physical controller detection & button/trigger capture via SDL3 (`libSDL3.so.0`), manual dropdown binding, Xbox/PS & Nintendo presets, `SDL_RumbleGamepad` vibration, hot-plug reconnect, stick deadzone, camera axis invert, and Southpaw stick swap.
  - **Mouse Right-Stick Camera**: Hold Right Mouse Button or press `F9` to capture cursor.
  - **Live Config Reload**: Changes saved to `config.ini` reload automatically inside the running game within 1 second (or immediately with `F7`).

### Live Desktop Hotkeys

| Hotkey | Action |
|---|---|
| `F3` | Toggle on-screen FPS counter |
| `F4` | Toggle 16:9 Letterbox ↔ Stretch |
| `F6` | Mute / Unmute audio |
| `F7` | Reload Control Mapper (`config.ini`) immediately |
| `F8` | Swap Gamepad Face Layout (Xbox/PS ↔ Nintendo) |
| `F9` | Toggle Mouse Camera Capture (`Esc` releases) |
| `F11` / `Alt+Enter` | Toggle Fullscreen |

---

## Verified Hardware Status

| Machine | CPU / GPU / OS | Verified Results |
|---|---|---|
| ThinkPad T480 | Intel i5-8350U (8T, `x86-64-v3`), 8 GB RAM, Intel UHD Graphics 620 (Vulkan 1.4), CachyOS Linux (Wayland `niri`) | **Balanced (720p + HUD 1080p + FSR)**: locked **30.0 FPS** on 3D Shibuya title (`GPU 18.86 ms`, `replay 7.29 ms`) • **1080p30 VP9 Opening Anime**: locked **30.0 FPS** (`replay 2.2 ms`) • **60 FPS Adaptive + 21:9 Ultrawide**: **60.0 FPS** in menus/transitions (`GPU 7.5 ms`), smooth adaptive pacing in heavy 3D |

---

## Building on Linux (Arch / CachyOS)

### 1. Dependencies
```bash
sudo pacman -S --needed clang lld cmake ninja pkgconf sdl3 libvpx vulkan-headers vulkan-icd-loader \
    python python-gobject gtk4 libadwaita dotnet-sdk-10.0
```
Create a Python venv for the static recompiler & font generator:
```bash
python -m venv private/venv
private/venv/bin/pip install capstone lz4 zstandard fonttools
```

### 2. Prepare Game Data, Shaders & Recompiled Code
1. Build host tools (`p5r_prep` and `spirv_harness` using [Ryubing](https://github.com/Ryubing/Ryujinx) shader translator sources in `private/third_party/ryubing`).
2. Extract ExeFS + Maxwell shaders in-place from your `.nsp`:
   ```bash
   private/build/importer/p5r_prep /path/to/p5r.nsp /path/to/prod.keys private/p5r /path/to/title.keys
   ```
3. Recompile `main` and `sdk` NSOs to C++20 (`private/p5r/gen/`):
   ```bash
   private/venv/bin/python -m recomp private/p5r/exefs/main --out private/p5r/gen/main ...
   private/venv/bin/python -m recomp private/p5r/exefs/sdk  --out private/p5r/gen/sdk ...
   ```
4. Translate Maxwell shaders to SPIR-V (`private/p5r/spirv/`):
   ```bash
   dotnet private/build/spirv_harness/bin/Release/net10.0/spirv_harness.dll ...
   ```
5. Configure and compile the native Linux x86_64 binary:
   ```bash
   cmake -S . -B private/p5r/build -G Ninja \
     -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
     -DCMAKE_EXE_LINKER_FLAGS="-fuse-ld=lld" \
     -DCMAKE_BUILD_TYPE=Release -DNX_GAME=p5r
   ninja -C private/p5r/build -j4 p5r   # use -j8 for fast incremental host rebuilds
   ```

### 3. Running
```bash
# Open GTK4 Launcher (presets, graphics, mods, saves)
tools/p5r-launcher.py

# Open directly to the interactive Control Mapper
tools/p5r-launcher.py --controls

# Launch directly from CLI (reads private/p5r/config.ini)
tools/p5r-linux.sh
tools/p5r-linux.sh balanced      # 720p + 1080p HUD + FSR + 30 FPS
tools/p5r-linux.sh performance   # Max FPS for iGPU (no crowd/bloom + dist cull)
tools/p5r-linux.sh docked        # Native 1080p
tools/p5r-linux.sh 60fps         # Adaptive 30-60 FPS
tools/p5r-linux.sh ultrawide     # Hor+ Ultrawide

# Inspect / sync upstream Android improvements
tools/sync-upstream.sh
```

---

## Credits & Acknowledgments

This Linux port stands on the shoulders of awesome open-source projects and contributors:

- **Persona 5 Royal Android Port & P5R Engine Hooks**: **[Brandon04Gonzalez/p5r-android](https://github.com/Brandon04Gonzalez/p5r-android)** by **Brandon04Gonzalez** (MIT License) — original P5R port, P5R frame-pacing/culling/GLSLC hooks, NVN/Vulkan optimizations (`NX_CLEARS_V2`, `NX_EXP_NO_WB`, `NX_HUD_1080`, `NX_ASYNC_PIPELINES`), mobile FSR 1.0 present pass, and Android launcher design.
- **Switch Static Recompilation Framework (`SwitchGamesRecomp`)**: **[BelmanteGu/SuperMarioWonderRecomp](https://github.com/BelmanteGu/SuperMarioWonderRecomp)** by **BelmanteGu (Projeto Belmante)** (MIT License) — AArch64-to-C++ static recompiler (`recomp/`), Horizon OS HLE kernel/services/FS/HID/audio/movie, NVN-to-Vulkan translation layer, in-place NSP/XCI/NCA importer (`nximport`), and Hor+ Ultrawide framework.
- **Maxwell-to-SPIR-V Shader Translator**: **[Ryujinx / Ryubing](https://github.com/Ryubing/Ryujinx)** (`Ryujinx.Graphics.Shader`, `Spv.Generator`, `Ryujinx.Common`, MIT License) — offline translation of Nintendo Switch Maxwell GPU shaders to Vulkan SPIR-V.
- **Third-Party Libraries & Toolchains**:
  - **[SDL3](https://libsdl.org/)** (zlib License) — Linux Wayland/X11 windowing, Vulkan surface creation, gamepad hot-plug/rumble, and 48 kHz audio playback.
  - **[libvpx](https://chromium.googlesource.com/webm/libvpx)** (BSD-3-Clause License) — Multi-threaded VP9 video decoding for Persona 5 Royal anime cutscenes on Linux.
  - **[GTK4](https://gtk.org/) & [Libadwaita](https://gnome.pages.gitlab.gnome.org/libadwaita/)** via **PyGObject** (LGPL-2.1+) — Native Linux desktop launcher, interactive Control Mapper, LayeredFS Mod Manager, and Save Backup/Restore UI.
  - **[Capstone](https://www.capstone-engine.org/)**, **[LZ4](https://github.com/lz4/lz4)**, **[Zstandard](https://github.com/facebook/zstd)**, **[fonttools](https://github.com/fonttools/fonttools)**, **[Khronos Vulkan Headers](https://github.com/KhronosGroup/Vulkan-Headers)**, and **[.NET Runtime](https://github.com/dotnet/runtime)** (MIT License).
- **Linux x86_64 Port & Desktop Tooling**: **sanixmon** ([`sanixmon/p5r-linux`](https://github.com/sanixmon/p5r-linux)) — Linux x86_64 in-place build workflow (`p5r_prep_cli`), `libvpx` VP9 movie backend, Linux Vulkan present pass/FSR/iGPU/SSE4.2 CRC32 optimizations, SDL3 audio latency A/V sync, persistent `config.ini` with live reload, interactive Keyboard & Gamepad Control Mapper, GTK4 Launcher/Mod/Save Manager, and upstream sync helper (developed with AI coding assistance).

---

## License

MIT License — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
