# Third-Party Notices

This repository and its Linux x86_64 / Android builds use or link against the following third-party open-source software:

## SwitchGamesRecomp / Super Mario Bros. Wonder Recomp

Upstream Switch static recompiler, Horizon OS HLE, and NVN-to-Vulkan runtime by **BelmanteGu (Projeto Belmante)** (<https://github.com/BelmanteGu/SuperMarioWonderRecomp>), licensed under the **MIT License**.

## Persona 5 Royal for Android (`p5r-android`)

Upstream Persona 5 Royal port, game hooks, NVN performance optimizations, and Android launcher by **Brandon04Gonzalez** (<https://github.com/Brandon04Gonzalez/p5r-android>), licensed under the **MIT License**.

## Ryujinx Shader Translator (`Ryujinx.Graphics.Shader`, `Spv.Generator`, `Ryujinx.Common`), from Ryubing

Used offline on Linux (`spirv_harness`) and built into `libspirvharness.so` on Android (`tools/maxwell/spirv_harness`, `games/p5r/tools/build_harness_android.sh`).

```text
MIT License

Copyright (c) Ryujinx Team and Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## .NET Runtime / NativeAOT (.NET Foundation and Contributors)

Used to run `spirv_harness` offline on Linux and compile `libspirvharness.so` on Android.

```text
The MIT License (MIT)

Copyright (c) .NET Foundation and Contributors

All rights reserved.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## SDL3 (Simple DirectMedia Layer)

Dynamically linked on Linux/macOS for windowing, Vulkan surface creation, gamepad hot-plug/rumble, keyboard/mouse input, and 48 kHz audio output (<https://libsdl.org/>). Licensed under the **zlib License**.

## libvpx (WebM VP8/VP9 Codec SDK)

Dynamically linked on Linux (`runtime/src/hle_movie.cpp`) for multi-threaded VP9 video decoding of Persona 5 Royal anime cutscenes (<https://chromium.googlesource.com/webm/libvpx>). Licensed under the **BSD 3-Clause License**.

## GTK4, Libadwaita, and PyGObject

Used dynamically on Linux by `tools/p5r-launcher.py` for the native desktop launcher, interactive Control Mapper, LayeredFS Mod Manager, and Save Backup/Restore UI. Licensed under **LGPL-2.1-or-later**.

## AMD FidelityFX Super Resolution 1.0 (FSR 1.0)

Single-pass mobile EASU + RCAS upscaling shaders (`runtime/src/nvn/nvn_present.cpp`), derived from AMD FidelityFX FSR 1.0 under the **MIT License**.
