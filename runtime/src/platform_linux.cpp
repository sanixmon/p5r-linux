// Linux host (x86-64): memory (mmap at fixed addresses), pthreads, an SDL3 window with an SDL-made Vulkan surface
// (X11 or Wayland, whichever SDL picked), SDL3 gamepad + keyboard, SDL3 audio, a signal crash handler and main.
//
// Same shape as platform_mac.cpp: main() starts the game (nx::boot) on its own thread and then runs the SDL event
// loop. Anything that touches the window (creating it, its Vulkan surface) is done on the main thread; the game's
// threads ask for it and wait. Input is sampled on the main thread into a snapshot read_pad() copies.
//
// Data: NX_DATA_ROOT or games/<game>'s pc_data_root ("private/<game>"): analysis/{main,sdk}.bin, extract/romfs, user/.
// Settings: NX_<KEY> environment variables, as on Windows and macOS.
#include <dlfcn.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <cerrno>
#include <climits>
#include <condition_variable>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <filesystem>
#include <fstream>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include <SDL3/SDL.h>
#include <SDL3/SDL_vulkan.h>

#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>

#include <nx/game.h>
#include <nx/runtime.h>

#include "kernel.h"
#include "platform.h"

namespace nx {
void boot();
namespace nvn {
bool present_toggle_fps();
bool present_toggle_stretch();
}  // namespace nvn
}  // namespace nx

namespace nx::plat {

uint64_t monotonic_ns();
bool make_dirs(const std::string& path);
std::string data_root();

namespace {

pthread_t g_main_thread;

// Work for the main thread (window creation, surfaces), run between event polls.
std::mutex g_main_lock;
std::deque<std::function<void()>> g_main_work;

void run_on_main(std::function<void()> fn) {
    if (pthread_equal(pthread_self(), g_main_thread)) {
        fn();
        return;
    }
    std::mutex m;
    std::condition_variable cv;
    bool done = false;
    {
        std::lock_guard lk(g_main_lock);
        g_main_work.push_back([&] {
            fn();
            std::lock_guard l2(m);
            done = true;
            cv.notify_one();
        });
    }
    std::unique_lock lk(m);
    cv.wait(lk, [&] { return done; });
}

SDL_Window* g_window = nullptr;
std::atomic<bool> g_minimized{false};
std::atomic<uint32_t> g_pixel_w{0}, g_pixel_h{0};
uint64_t g_toast_until_ns = 0;

std::mutex g_pad_lock;
PadState g_pad;

SDL_Gamepad* g_gamepad = nullptr;
SDL_JoystickID g_gamepad_id = 0;
std::atomic<bool> g_gamepad_swap{false};  // false: Nintendo (East=A), true: Xbox/PS (South=A)
std::atomic<int> g_vibration_pct{100};
std::atomic<int> g_deadzone{7849};
std::atomic<float> g_rumble_target{0.0f};
std::atomic<bool> g_rumble_dirty{false};
uint64_t g_rumble_last_ns = 0;

std::atomic<bool> g_mouse_camera_enabled{true};
std::atomic<int> g_mouse_sensitivity{100};
std::atomic<bool> g_invert_rx{false};
std::atomic<bool> g_invert_ry{false};
std::atomic<bool> g_swap_sticks{false};
bool g_mouse_captured = false;
float g_mouse_dx = 0.0f, g_mouse_dy = 0.0f;
bool g_audio_muted = false;

enum BindAction : int {
    kActA = 0, kActB, kActX, kActY,
    kActL, kActR, kActZL, kActZR,
    kActPlus, kActMinus, kActStickL, kActStickR,
    kActDpadUp, kActDpadDown, kActDpadLeft, kActDpadRight,
    kActLStickUp, kActLStickDown, kActLStickLeft, kActLStickRight,
    kActRStickUp, kActRStickDown, kActRStickLeft, kActRStickRight,
    kActCount
};

enum PadInput : int {
    kPadNone = 0,
    kPadSouth, kPadEast, kPadWest, kPadNorth,
    kPadLB, kPadRB, kPadLT, kPadRT,
    kPadStart, kPadBack, kPadGuide,
    kPadL3, kPadR3,
    kPadDpUp, kPadDpDown, kPadDpLeft, kPadDpRight,
};

constexpr int kPadBindCount = 16;  // kActA .. kActDpadRight
std::array<std::vector<SDL_Scancode>, kActCount> g_keybinds;
std::array<PadInput, kPadBindCount> g_padbinds{};
std::filesystem::file_time_type g_config_mtime{};
bool g_has_config_mtime = false;
uint64_t g_last_config_poll_ns = 0;

int parse_action_name(const std::string& k) {
    static const char* kNames[kActCount] = {
        "a", "b", "x", "y",
        "l", "r", "zl", "zr",
        "plus", "minus", "stick_l", "stick_r",
        "dpad_up", "dpad_down", "dpad_left", "dpad_right",
        "lstick_up", "lstick_down", "lstick_left", "lstick_right",
        "rstick_up", "rstick_down", "rstick_left", "rstick_right",
    };
    for (int i = 0; i < kActCount; i++)
        if (k == kNames[i]) return i;
    return -1;
}

PadInput parse_pad_input(const std::string& s) {
    if (s == "south" || s == "a") return kPadSouth;
    if (s == "east" || s == "b") return kPadEast;
    if (s == "west" || s == "x") return kPadWest;
    if (s == "north" || s == "y") return kPadNorth;
    if (s == "lb" || s == "l1" || s == "left_shoulder") return kPadLB;
    if (s == "rb" || s == "r1" || s == "right_shoulder") return kPadRB;
    if (s == "lt" || s == "l2" || s == "left_trigger") return kPadLT;
    if (s == "rt" || s == "r2" || s == "right_trigger") return kPadRT;
    if (s == "start" || s == "options") return kPadStart;
    if (s == "back" || s == "select" || s == "share") return kPadBack;
    if (s == "guide" || s == "home") return kPadGuide;
    if (s == "l3" || s == "left_stick") return kPadL3;
    if (s == "r3" || s == "right_stick") return kPadR3;
    if (s == "dpup" || s == "dpad_up") return kPadDpUp;
    if (s == "dpdown" || s == "dpad_down") return kPadDpDown;
    if (s == "dpleft" || s == "dpad_left") return kPadDpLeft;
    if (s == "dpright" || s == "dpad_right") return kPadDpRight;
    return kPadNone;
}

bool pad_input_pressed(SDL_Gamepad* pad, PadInput pi) {
    switch (pi) {
        case kPadSouth: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_SOUTH);
        case kPadEast: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_EAST);
        case kPadWest: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_WEST);
        case kPadNorth: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_NORTH);
        case kPadLB: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_LEFT_SHOULDER);
        case kPadRB: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER);
        case kPadLT: return SDL_GetGamepadAxis(pad, SDL_GAMEPAD_AXIS_LEFT_TRIGGER) > 12000;
        case kPadRT: return SDL_GetGamepadAxis(pad, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) > 12000;
        case kPadStart: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_START);
        case kPadBack: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_BACK);
        case kPadGuide: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_GUIDE);
        case kPadL3: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_LEFT_STICK);
        case kPadR3: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_RIGHT_STICK);
        case kPadDpUp: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_DPAD_UP);
        case kPadDpDown: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_DPAD_DOWN);
        case kPadDpLeft: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_DPAD_LEFT);
        case kPadDpRight: return SDL_GetGamepadButton(pad, SDL_GAMEPAD_BUTTON_DPAD_RIGHT);
        default: return false;
    }
}

void reset_default_keybinds() {
    for (auto& v : g_keybinds) v.clear();
    g_keybinds[kActA] = {SDL_SCANCODE_SPACE, SDL_SCANCODE_F};
    g_keybinds[kActB] = {SDL_SCANCODE_LSHIFT, SDL_SCANCODE_BACKSPACE};
    g_keybinds[kActX] = {SDL_SCANCODE_J, SDL_SCANCODE_X};
    g_keybinds[kActY] = {SDL_SCANCODE_K, SDL_SCANCODE_V};
    g_keybinds[kActL] = {SDL_SCANCODE_Q};
    g_keybinds[kActR] = {SDL_SCANCODE_E};
    g_keybinds[kActZL] = {SDL_SCANCODE_Z, SDL_SCANCODE_1};
    g_keybinds[kActZR] = {SDL_SCANCODE_C, SDL_SCANCODE_3};
    g_keybinds[kActPlus] = {SDL_SCANCODE_RETURN};
    g_keybinds[kActMinus] = {SDL_SCANCODE_ESCAPE, SDL_SCANCODE_TAB};
    g_keybinds[kActStickL] = {SDL_SCANCODE_LCTRL};
    g_keybinds[kActStickR] = {SDL_SCANCODE_R};
    g_keybinds[kActDpadUp] = {SDL_SCANCODE_UP};
    g_keybinds[kActDpadDown] = {SDL_SCANCODE_DOWN};
    g_keybinds[kActDpadLeft] = {SDL_SCANCODE_LEFT};
    g_keybinds[kActDpadRight] = {SDL_SCANCODE_RIGHT};
    g_keybinds[kActLStickUp] = {SDL_SCANCODE_W};
    g_keybinds[kActLStickDown] = {SDL_SCANCODE_S};
    g_keybinds[kActLStickLeft] = {SDL_SCANCODE_A};
    g_keybinds[kActLStickRight] = {SDL_SCANCODE_D};
    g_keybinds[kActRStickUp] = {SDL_SCANCODE_KP_8};
    g_keybinds[kActRStickDown] = {SDL_SCANCODE_KP_2};
    g_keybinds[kActRStickLeft] = {SDL_SCANCODE_LEFTBRACKET, SDL_SCANCODE_KP_4};
    g_keybinds[kActRStickRight] = {SDL_SCANCODE_RIGHTBRACKET, SDL_SCANCODE_KP_6};
}

void reset_default_padbinds(bool xbox_layout) {
    g_padbinds[kActA] = xbox_layout ? kPadSouth : kPadEast;
    g_padbinds[kActB] = xbox_layout ? kPadEast : kPadSouth;
    g_padbinds[kActX] = xbox_layout ? kPadWest : kPadNorth;
    g_padbinds[kActY] = xbox_layout ? kPadNorth : kPadWest;
    g_padbinds[kActL] = kPadLB;
    g_padbinds[kActR] = kPadRB;
    g_padbinds[kActZL] = kPadLT;
    g_padbinds[kActZR] = kPadRT;
    g_padbinds[kActPlus] = kPadStart;
    g_padbinds[kActMinus] = kPadBack;
    g_padbinds[kActStickL] = kPadL3;
    g_padbinds[kActStickR] = kPadR3;
    g_padbinds[kActDpadUp] = kPadDpUp;
    g_padbinds[kActDpadDown] = kPadDpDown;
    g_padbinds[kActDpadLeft] = kPadDpLeft;
    g_padbinds[kActDpadRight] = kPadDpRight;
}

void set_title_toast(const std::string& msg) {
    if (!g_window) return;
    std::string title = std::string(nx::game::kInfo.title) + " — " + msg;
    SDL_SetWindowTitle(g_window, title.c_str());
    g_toast_until_ns = monotonic_ns() + 2'500'000'000ull;
    nx::log("platform: %s", msg.c_str());
}

void tick_title_toast() {
    if (g_toast_until_ns && g_window && monotonic_ns() >= g_toast_until_ns) {
        SDL_SetWindowTitle(g_window, nx::game::kInfo.title);
        g_toast_until_ns = 0;
    }
}

std::string trim_ws(std::string s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return {};
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

std::string to_lower_ascii(std::string s) {
    for (char& ch : s) ch = char(std::tolower(static_cast<unsigned char>(ch)));
    return s;
}

std::string to_upper_ascii(std::string s) {
    for (char& ch : s) ch = char(std::toupper(static_cast<unsigned char>(ch)));
    return s;
}

void write_default_config(const std::string& path) {
    std::ofstream out(path);
    if (!out) return;
    out << "# Persona 5 Royal (p5r-linux) Configuration\n"
        << "# CLI environment variables (NX_*) always override values in this file.\n"
        << "# Hotkeys: F3=FPS, F4=Aspect/Stretch, F6=Mute, F8=Xbox/Nintendo Swap, F9=Mouse Camera, F11=Fullscreen\n\n"
        << "[display]\n"
        << "# Resolution: 720p (handheld, fastest), 1080p (docked), or WxH\n"
        << "resolution = 720p\n"
        << "fullscreen = 0\n"
        << "# 0 = keep 16:9 aspect (letterbox), 1 = stretch to fill window\n"
        << "stretch = 0\n"
        << "# AMD FSR 1.0 upscaling + sharpening (engages when upscaling e.g. 720p -> 1080p)\n"
        << "fsr = 1\n"
        << "fsr_sharp = 0.2\n"
        << "# Render 1080p sharp HUD/text over 720p 3D scene\n"
        << "hud_1080 = 1\n"
        << "# Hor+ ultrawide (0 = off, 1 = match window aspect, or 21:9)\n"
        << "ultrawide = 0\n"
        << "# On-screen FPS counter (live toggle: F3)\n"
        << "show_fps = 0\n\n"
        << "[graphics]\n"
        << "# Quick preset: custom, balanced (UHD 620), performance, high (1080p), 60fps (adaptive)\n"
        << "# Explicit keys below override preset values; CLI env vars override everything.\n"
        << "preset = balanced\n"
        << "# Frame rate cap: 30 (default) or 60 (adaptive 30-60 fps)\n"
        << "fps_cap = 30\n"
        << "shadows = 1\n"
        << "# Half-resolution shadows (1 = faster on integrated GPU, 0 = original)\n"
        << "low_shadows = 1\n"
        << "# Anisotropic filtering cap (1..16; 4 recommended on Intel UHD 620)\n"
        << "max_aniso = 4\n"
        << "# 3D texture mip LOD bias (0 = sharp, 0.5..1.0 = lower bandwidth)\n"
        << "lod_bias = 0\n"
        << "disable_bloom = 0\n"
        << "no_crowd = 0\n"
        << "dist_cull = 0\n"
        << "dist_scale = 0.75\n\n"
        << "[input]\n"
        << "# Gamepad face buttons: xbox (South=A, East=B) or nintendo (East=A, South=B). Live toggle: F8\n"
        << "gamepad_layout = xbox\n"
        << "# Vibration strength 0..100 (0 = off)\n"
        << "vibration = 100\n"
        << "# Analog stick deadzone (0..16000)\n"
        << "deadzone = 7849\n"
        << "# Mouse right-stick camera (hold Right Mouse Button, or toggle capture with F9)\n"
        << "mouse_camera = 1\n"
        << "mouse_sensitivity = 100\n"
        << "invert_rx = 0\n"
        << "invert_ry = 0\n"
        << "swap_sticks = 0\n\n"
        << "[system]\n"
        << "# Language: auto, en-US, es, fr, de, it, ja, ko, zh-Hans, zh-Hant\n"
        << "language = auto\n";
}

void parse_keybind_list(int act, const std::string& val) {
    if (act < 0 || act >= kActCount) return;
    g_keybinds[act].clear();
    std::string lower = to_lower_ascii(val);
    if (lower.empty() || lower == "none" || lower == "unbound") return;
    size_t start = 0;
    while (start <= val.size()) {
        size_t comma = val.find(',', start);
        std::string tok = trim_ws(comma == std::string::npos ? val.substr(start) : val.substr(start, comma - start));
        if (!tok.empty() && to_lower_ascii(tok) != "none") {
            SDL_Scancode sc = SDL_GetScancodeFromName(tok.c_str());
            if (sc != SDL_SCANCODE_UNKNOWN)
                g_keybinds[act].push_back(sc);
            else
                nx::log("config: unknown keyboard key '%s'", tok.c_str());
        }
        if (comma == std::string::npos) break;
        start = comma + 1;
    }
}

void load_controls_from_config(const std::string& path, bool live_reload) {
    std::ifstream in(path);
    if (!in) return;

    std::string section;
    std::vector<std::pair<int, std::string>> kb_overrides;
    std::vector<std::pair<int, PadInput>> pad_overrides;
    bool saw_layout = false;
    bool file_xbox = g_gamepad_swap.load(std::memory_order_relaxed);
    int file_vib = g_vibration_pct.load(std::memory_order_relaxed);
    int file_dz = g_deadzone.load(std::memory_order_relaxed);
    bool file_mcam = g_mouse_camera_enabled.load(std::memory_order_relaxed);
    int file_msens = g_mouse_sensitivity.load(std::memory_order_relaxed);
    bool file_inv_rx = false, file_inv_ry = false, file_swap_sticks = false;

    std::string line;
    while (std::getline(in, line)) {
        std::string t = trim_ws(line);
        if (t.empty() || t[0] == '#' || t[0] == ';') continue;
        if (t.front() == '[' && t.back() == ']') {
            section = to_lower_ascii(trim_ws(t.substr(1, t.size() - 2)));
            continue;
        }
        size_t eq = t.find('=');
        if (eq == std::string::npos) continue;
        std::string key = to_lower_ascii(trim_ws(t.substr(0, eq)));
        std::string val = trim_ws(t.substr(eq + 1));
        if (key.empty()) continue;

        if (section == "keybinds") {
            int act = parse_action_name(key);
            if (act >= 0) kb_overrides.emplace_back(act, val);
        } else if (section == "padbinds") {
            int act = parse_action_name(key);
            if (act >= 0 && act < kPadBindCount) pad_overrides.emplace_back(act, parse_pad_input(to_lower_ascii(val)));
        } else if (section == "input" || section.empty()) {
            if (key == "gamepad_layout") {
                std::string v = to_lower_ascii(val);
                file_xbox = (v == "1" || v == "xbox" || v == "pc" || v == "ps" || v == "playstation");
                saw_layout = true;
            } else if (key == "vibration") {
                file_vib = std::clamp(std::atoi(val.c_str()), 0, 100);
            } else if (key == "deadzone") {
                file_dz = std::clamp(std::atoi(val.c_str()), 0, 16000);
            } else if (key == "mouse_camera") {
                file_mcam = (val != "0" && to_lower_ascii(val) != "false");
            } else if (key == "mouse_sensitivity") {
                file_msens = std::clamp(std::atoi(val.c_str()), 10, 400);
            } else if (key == "invert_rx") {
                file_inv_rx = (val == "1" || to_lower_ascii(val) == "true");
            } else if (key == "invert_ry") {
                file_inv_ry = (val == "1" || to_lower_ascii(val) == "true");
            } else if (key == "swap_sticks") {
                file_swap_sticks = (val == "1" || to_lower_ascii(val) == "true");
            }
        }
    }

    if (live_reload) {
        if (saw_layout) g_gamepad_swap.store(file_xbox, std::memory_order_relaxed);
        g_vibration_pct.store(file_vib, std::memory_order_relaxed);
        g_deadzone.store(file_dz, std::memory_order_relaxed);
        g_mouse_camera_enabled.store(file_mcam, std::memory_order_relaxed);
        g_mouse_sensitivity.store(file_msens, std::memory_order_relaxed);
    }
    g_invert_rx.store(file_inv_rx, std::memory_order_relaxed);
    g_invert_ry.store(file_inv_ry, std::memory_order_relaxed);
    g_swap_sticks.store(file_swap_sticks, std::memory_order_relaxed);

    reset_default_keybinds();
    for (const auto& [act, val] : kb_overrides) parse_keybind_list(act, val);

    reset_default_padbinds(g_gamepad_swap.load(std::memory_order_relaxed));
    for (const auto& [act, pi] : pad_overrides) g_padbinds[act] = pi;

    std::error_code ec;
    auto mt = std::filesystem::last_write_time(path, ec);
    if (!ec) g_config_mtime = mt, g_has_config_mtime = true;

    if (live_reload || !kb_overrides.empty() || !pad_overrides.empty())
        nx::log("input: %s custom controls (%zu keybinds, %zu padbinds, invert=%d/%d, swap_sticks=%d)",
                live_reload ? "reloaded" : "loaded", kb_overrides.size(), pad_overrides.size(),
                int(file_inv_rx), int(file_inv_ry), int(file_swap_sticks));
}

void maybe_reload_controls() {
    uint64_t now = monotonic_ns();
    if (now - g_last_config_poll_ns < 1'000'000'000ull) return;
    g_last_config_poll_ns = now;
    std::string path = data_root() + "/config.ini";
    std::error_code ec;
    auto mt = std::filesystem::last_write_time(path, ec);
    if (ec) return;
    if (!g_has_config_mtime || mt != g_config_mtime) {
        load_controls_from_config(path, true);
        set_title_toast("Controls reloaded from config.ini");
    }
}

void load_config_ini() {
    std::string root = data_root();
    make_dirs(root);
    std::string path = root + "/config.ini";
    if (!std::filesystem::exists(path)) write_default_config(path);
    std::ifstream in(path);
    if (!in) return;

    auto set_default = [](const char* env_key, const std::string& val) {
        if (!val.empty()) setenv(env_key, val.c_str(), 0);  // never override explicit CLI env vars
    };

    int loaded = 0;
    std::string preset_name;
    std::string section;
    std::string line;
    while (std::getline(in, line)) {
        std::string t = trim_ws(line);
        if (t.empty() || t[0] == '#' || t[0] == ';') continue;
        if (t.front() == '[' && t.back() == ']') {
            section = to_lower_ascii(trim_ws(t.substr(1, t.size() - 2)));
            continue;
        }
        if (section == "keybinds" || section == "padbinds") continue;
        size_t eq = t.find('=');
        if (eq == std::string::npos) continue;
        std::string key = to_lower_ascii(trim_ws(t.substr(0, eq)));
        std::string val = trim_ws(t.substr(eq + 1));
        if (key.empty()) continue;

        if (key == "preset") {
            preset_name = to_lower_ascii(val);
        } else if (key == "resolution") {
            std::string v = to_lower_ascii(val);
            if (v == "1080p" || v == "1080" || v == "1920x1080") {
                set_default("NX_HANDHELD", "0");
                set_default("NX_RESOLUTION", "1920x1080");
            } else if (v == "720p" || v == "720" || v == "1280x720") {
                set_default("NX_HANDHELD", "1");
                set_default("NX_RESOLUTION", "1280x720");
            } else if (v == "540p" || v == "540" || v == "960x540") {
                set_default("NX_HANDHELD", "1");
                set_default("NX_RESOLUTION", "960x540");
            } else if (v == "480p" || v == "480") {
                set_default("NX_HANDHELD", "1");
                set_default("NX_RESOLUTION", "854x480");
            } else if (v == "360p" || v == "360") {
                set_default("NX_HANDHELD", "1");
                set_default("NX_RESOLUTION", "640x360");
            } else {
                set_default("NX_RESOLUTION", val);
            }
        } else if (key == "fullscreen") {
            set_default("NX_FULLSCREEN", val);
        } else if (key == "stretch") {
            set_default("NX_STRETCH", val);
        } else if (key == "fsr") {
            set_default("NX_FSR", val);
        } else if (key == "fsr_sharp") {
            set_default("NX_FSR_SHARP", val);
        } else if (key == "hud_1080") {
            set_default("NX_HUD_1080", val);
        } else if (key == "ultrawide") {
            if (val != "0" && to_lower_ascii(val) != "off" && to_lower_ascii(val) != "false")
                set_default("NX_ULTRAWIDE", val);
        } else if (key == "show_fps") {
            set_default("NX_SHOW_FPS", val);
        } else if (key == "fps_cap") {
            set_default("NX_FPS_CAP", val);
        } else if (key == "shadows") {
            set_default("NX_SHADOWS", val);
        } else if (key == "low_shadows") {
            set_default("NX_MALI_LOW_SHADOWS", val);
        } else if (key == "max_aniso") {
            set_default("NX_MAX_ANISO", val);
        } else if (key == "lod_bias") {
            set_default("NX_LOD_BIAS", val);
        } else if (key == "disable_bloom") {
            set_default("NX_DISABLE_BLOOM", val);
        } else if (key == "no_crowd") {
            set_default("NX_NO_CROWD", val);
        } else if (key == "dist_cull") {
            set_default("NX_P5R_DIST_CULL", val);
        } else if (key == "dist_scale") {
            set_default("NX_P5R_DIST_SCALE", val);
        } else if (key == "gamepad_layout") {
            std::string v = to_lower_ascii(val);
            bool xbox = (v == "1" || v == "xbox" || v == "pc" || v == "ps" || v == "playstation");
            set_default("NX_GAMEPAD_LAYOUT", xbox ? "1" : "0");
        } else if (key == "vibration") {
            set_default("NX_VIBRATION", val);
        } else if (key == "deadzone") {
            set_default("NX_DEADZONE", val);
        } else if (key == "mouse_camera") {
            set_default("NX_MOUSE_CAMERA", val);
        } else if (key == "mouse_sensitivity") {
            set_default("NX_MOUSE_SENSITIVITY", val);
        } else if (key == "language") {
            if (to_lower_ascii(val) != "auto") set_default("NX_LANGUAGE", val);
        } else if (key.rfind("nx_", 0) == 0) {
            std::string upper = to_upper_ascii(key);
            set_default(upper.c_str(), val);
        } else {
            continue;
        }
        loaded++;
    }

    // Apply preset fallback defaults for any keys left unset by CLI or explicit config.ini entries.
    if (preset_name == "balanced") {
        set_default("NX_HANDHELD", "1");
        set_default("NX_RESOLUTION", "1280x720");
        set_default("NX_HUD_1080", "1");
        set_default("NX_FSR", "1");
        set_default("NX_SHADOWS", "1");
        set_default("NX_MALI_LOW_SHADOWS", "1");
        set_default("NX_MAX_ANISO", "4");
        set_default("NX_FPS_CAP", "30");
    } else if (preset_name == "performance" || preset_name == "light") {
        set_default("NX_HANDHELD", "1");
        set_default("NX_RESOLUTION", "1280x720");
        set_default("NX_HUD_1080", "0");
        set_default("NX_FSR", "1");
        set_default("NX_SHADOWS", "1");
        set_default("NX_MALI_LOW_SHADOWS", "1");
        set_default("NX_DISABLE_BLOOM", "1");
        set_default("NX_NO_CROWD", "1");
        set_default("NX_P5R_DIST_CULL", "1");
        set_default("NX_P5R_DIST_SCALE", "0.65");
        set_default("NX_MAX_ANISO", "2");
        set_default("NX_LOD_BIAS", "0.5");
        set_default("NX_FPS_CAP", "30");
    } else if (preset_name == "high" || preset_name == "docked" || preset_name == "1080p") {
        set_default("NX_HANDHELD", "0");
        set_default("NX_RESOLUTION", "1920x1080");
        set_default("NX_HUD_1080", "0");
        set_default("NX_FSR", "0");
        set_default("NX_SHADOWS", "1");
        set_default("NX_MALI_LOW_SHADOWS", "0");
        set_default("NX_MAX_ANISO", "8");
        set_default("NX_FPS_CAP", "30");
    } else if (preset_name == "60fps") {
        set_default("NX_HANDHELD", "1");
        set_default("NX_RESOLUTION", "1280x720");
        set_default("NX_HUD_1080", "0");
        set_default("NX_FSR", "1");
        set_default("NX_SHADOWS", "1");
        set_default("NX_MALI_LOW_SHADOWS", "1");
        set_default("NX_MAX_ANISO", "4");
        set_default("NX_FPS_CAP", "60");
        set_default("NX_GOVERNOR", "1");
    }

    // Hydrate runtime input settings from effective env values.
    if (const char* e = std::getenv("NX_GAMEPAD_LAYOUT"))
        g_gamepad_swap.store(e[0] == '1' || std::strcmp(e, "xbox") == 0, std::memory_order_relaxed);
    if (const char* e = std::getenv("NX_VIBRATION"))
        g_vibration_pct.store(std::clamp(std::atoi(e), 0, 100), std::memory_order_relaxed);
    if (const char* e = std::getenv("NX_DEADZONE"))
        g_deadzone.store(std::clamp(std::atoi(e), 0, 16000), std::memory_order_relaxed);
    if (const char* e = std::getenv("NX_MOUSE_CAMERA"))
        g_mouse_camera_enabled.store(e[0] != '0', std::memory_order_relaxed);
    if (const char* e = std::getenv("NX_MOUSE_SENSITIVITY"))
        g_mouse_sensitivity.store(std::clamp(std::atoi(e), 10, 400), std::memory_order_relaxed);

    if (const char* h = std::getenv("NX_HANDHELD"); h && h[0] == '0') unsetenv("NX_HANDHELD");
    const bool is_handheld = [] {
        const char* h = std::getenv("NX_HANDHELD");
        return h && h[0] != '\0' && h[0] != '0';
    }();
    nx::log("config: loaded %s (%d entries; mode=%s, layout=%s, vibration=%d%%, mouse_cam=%d)", path.c_str(), loaded,
            is_handheld ? "handheld-720p" : "docked-1080p",
            g_gamepad_swap.load() ? "xbox" : "nintendo", g_vibration_pct.load(), int(g_mouse_camera_enabled.load()));
    load_controls_from_config(path, false);
}

}  // namespace

// ---- memory ---------------------------------------------------------------------------------------------------

bool reserve(uint64_t addr, uint64_t size) {
    void* p = mmap(reinterpret_cast<void*>(addr), size, PROT_NONE,
                   MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED_NOREPLACE, -1, 0);
    if (p == MAP_FAILED) return false;
    if (uint64_t(p) != addr) {  // kernels before 4.17 take MAP_FIXED_NOREPLACE as a hint
        munmap(p, size);
        return false;
    }
    return true;
}

bool commit(uint64_t addr, uint64_t size) {
    uint64_t page = uint64_t(getpagesize()) - 1;
    uint64_t a = addr & ~page, e = (addr + size + page) & ~page;
    return mprotect(reinterpret_cast<void*>(a), e - a, PROT_READ | PROT_WRITE) == 0;
}

// As on macOS: only whole host pages are released (MADV_DONTNEED gives zero pages back on the next touch); the freed
// part of a page shared with live data is zeroed instead. With 4 KiB host pages that is the guest's own granule.
void decommit(uint64_t addr, uint64_t size) {
    uint64_t page = uint64_t(getpagesize());
    uint64_t lo = (addr + page - 1) & ~(page - 1), hi = (addr + size) & ~(page - 1);
    if (lo >= hi) {
        std::memset(reinterpret_cast<void*>(addr), 0, size);
        return;
    }
    if (addr < lo) std::memset(reinterpret_cast<void*>(addr), 0, lo - addr);
    if (hi < addr + size) std::memset(reinterpret_cast<void*>(hi), 0, addr + size - hi);
    madvise(reinterpret_cast<void*>(lo), hi - lo, MADV_DONTNEED);
    mprotect(reinterpret_cast<void*>(lo), hi - lo, PROT_NONE);
}

// ---- threads and time -----------------------------------------------------------------------------------------

struct ThreadStart {
    ThreadFn fn;
    void* arg;
};

static void* thread_entry(void* p) {
    ThreadStart s = *static_cast<ThreadStart*>(p);
    delete static_cast<ThreadStart*>(p);
    s.fn(s.arg);
    return nullptr;
}

void start_thread(ThreadFn fn, void* arg, size_t stack_size) {
    pthread_attr_t a;
    pthread_attr_init(&a);
    size_t page = size_t(getpagesize()) - 1;
    pthread_attr_setstacksize(&a, std::max<size_t>((stack_size + page) & ~page, PTHREAD_STACK_MIN));
    pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    pthread_t t;
    pthread_create(&t, &a, thread_entry, new ThreadStart{fn, arg});
    pthread_attr_destroy(&a);
}

void exit_thread() { pthread_exit(nullptr); }
void exit_process(int code) {
    std::fflush(nullptr);
    _exit(code);
}

void sleep_ns(int64_t ns) {
    timespec ts{time_t(ns / 1000000000), long(ns % 1000000000)};
    while (clock_nanosleep(CLOCK_MONOTONIC, 0, &ts, &ts) == EINTR) {
    }
}

void yield() { sched_yield(); }

void set_thread_name(const char* name) {
    char n[16];  // the kernel keeps 15 characters
    std::snprintf(n, sizeof n, "%s", name);
    pthread_setname_np(pthread_self(), n);
}

int64_t current_thread_id() { return int64_t(syscall(SYS_gettid)); }
void pin_current_thread_to_big_cores(const char*) {}
void pin_current_thread_to_core(int, const char*) {}
void pin_current_thread_to_little_cores(const char*) {}
void reset_current_thread_affinity(const char*) {}
void set_thread_priority(int) {}

bool profile(const int64_t*, const uint64_t* const*, size_t, int, const std::string&) { return false; }  // use perf

uint64_t monotonic_ns() {
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return uint64_t(ts.tv_sec) * 1000000000ull + uint64_t(ts.tv_nsec);
}

// ---- files and output -----------------------------------------------------------------------------------------

FILE* fopen_utf8(const std::string& path, const char* mode) { return std::fopen(path.c_str(), mode); }
int64_t ftell64(FILE* f) { return ftello(f); }
int fseek64(FILE* f, int64_t off, int origin) { return fseeko(f, off, origin); }

uint64_t read_at(FILE* f, int64_t off, void* buf, uint64_t size) {
    if (size > uint64_t(SSIZE_MAX)) return 0;  // the game passes -1 as "everything": fread read nothing
    int fd = fileno(f);
    uint64_t done = 0;
    while (done < size) {
        ssize_t n = pread(fd, static_cast<uint8_t*>(buf) + done, size_t(size - done), off + int64_t(done));
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        done += uint64_t(n);
    }
    return done;
}

bool make_dirs(const std::string& path) {
    std::error_code ec;
    std::filesystem::create_directories(path, ec);
    return !ec;
}

void log_line(const char* line) { std::fprintf(stderr, "%s\n", line); }

std::string data_root() {
    const char* r = std::getenv("NX_DATA_ROOT");
    return r ? r : nx::game::kInfo.pc_data_root;
}

const char* get_pipeline_cache_path() { return nullptr; }

std::string setting(const std::string& key) {
    std::string env = "NX_";
    for (char ch : key) env += char(std::toupper(static_cast<unsigned char>(ch)));
    const char* v = std::getenv(env.c_str());
    return v ? v : "";
}

// LANG ("es_MX.UTF-8") as "es-MX".
std::string system_language() {
    const char* l = std::getenv("LANG");
    std::string s = l ? l : "";
    s = s.substr(0, s.find_first_of(".@"));
    for (char& ch : s)
        if (ch == '_') ch = '-';
    return s == "C" || s == "POSIX" ? "" : s;
}

// ---- window ---------------------------------------------------------------------------------------------------

bool headless() {
    static const bool on = std::getenv("NX_HEADLESS") != nullptr;
    return on;
}

void* create_window() {
    run_on_main([] {
        if (g_window) return;
        int w = 1280, h = 720;
        std::string r = setting("resolution");
        if (!r.empty()) {
            if (r == "540" || r == "960x540") w = 960, h = 540;
            else if (r == "1080" || r == "1920x1080") w = 1920, h = 1080;
            else if (r == "720" || r == "1280x720") w = 1280, h = 720;
            else std::sscanf(r.c_str(), "%dx%d", &w, &h);
        }
        g_window = SDL_CreateWindow(nx::game::kInfo.title, w, h,
                                    SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY | SDL_WINDOW_VULKAN |
                                        (headless() ? SDL_WINDOW_HIDDEN : 0));
        if (!g_window) {
            log_line(SDL_GetError());
            return;
        }
        if (!headless()) {
            SDL_RaiseWindow(g_window);
            if (setting("fullscreen") == "1") SDL_SetWindowFullscreen(g_window, true);
        }
        int pw = 0, ph = 0;
        SDL_GetWindowSizeInPixels(g_window, &pw, &ph);
        g_pixel_w = uint32_t(pw), g_pixel_h = uint32_t(ph);
    });
    return g_window;  // the Vulkan surface is made from it (on the main thread, vulkan_create_surface)
}

void release_window(void*) {}
uint64_t window_generation() { return 1; }
bool window_minimized() { return g_minimized; }

void window_size(uint32_t& w, uint32_t& h) {
    w = g_pixel_w;
    h = g_pixel_h;
}

void screen_size(uint32_t& w, uint32_t& h) { window_size(w, h); }
float default_render_scale() { return 1.0f; }

// ---- input: SDL3 gamepad (hot-plug, Xbox/Nintendo layout, rumble) + keyboard + mouse camera -------------------

static void open_gamepad(SDL_JoystickID preferred = 0) {
    if (g_gamepad) return;
    SDL_JoystickID pick = preferred;
    if (!pick) {
        int n = 0;
        SDL_JoystickID* ids = SDL_GetGamepads(&n);
        if (ids && n > 0) pick = ids[0];
        SDL_free(ids);
    }
    if (!pick) return;
    g_gamepad = SDL_OpenGamepad(pick);
    if (g_gamepad) {
        g_gamepad_id = pick;
        const char* name = SDL_GetGamepadName(g_gamepad);
        nx::log("input: gamepad connected: %s (layout: %s)", name ? name : "unknown",
                g_gamepad_swap.load(std::memory_order_relaxed) ? "xbox/ps" : "nintendo");
    }
}

static void close_gamepad() {
    if (!g_gamepad) return;
    SDL_RumbleGamepad(g_gamepad, 0, 0, 0);
    SDL_CloseGamepad(g_gamepad);
    g_gamepad = nullptr;
    g_gamepad_id = 0;
    nx::log("input: gamepad disconnected");
}

static void update_gamepad_rumble() {
    if (!g_gamepad) return;
    const float s = g_rumble_target.load(std::memory_order_relaxed);
    const bool dirty = g_rumble_dirty.exchange(false, std::memory_order_relaxed);
    const uint64_t now = monotonic_ns();
    // Refresh active rumble every 400 ms so it holds continuously until the game stops it.
    if (!dirty && !(s > 0.0f && now - g_rumble_last_ns >= 400'000'000ull)) return;
    const float pct = float(g_vibration_pct.load(std::memory_order_relaxed)) / 100.0f;
    const float eff = std::clamp(s * pct, 0.0f, 1.0f);
    const uint16_t low = uint16_t(eff * 65535.0f);
    const uint16_t high = uint16_t(eff * 65535.0f);
    SDL_RumbleGamepad(g_gamepad, low, high, eff > 0.0f ? 1000 : 0);
    g_rumble_last_ns = now;
}

static void sample_input() {
    PadState p;
    if (!g_gamepad) open_gamepad();
    if (g_gamepad && !SDL_GamepadConnected(g_gamepad)) {
        close_gamepad();
        open_gamepad();
    }
    update_gamepad_rumble();

    if (g_gamepad) {
        const int dz = g_deadzone.load(std::memory_order_relaxed);
        static const uint64_t kActBits[kPadBindCount] = {
            kA, kB, kX, kY, kL, kR, kZL, kZR, kPlus, kMinus, kStickL, kStickR,
            kUp, kDown, kLeft, kRight,
        };
        for (int i = 0; i < kPadBindCount; i++)
            if (pad_input_pressed(g_gamepad, g_padbinds[i])) p.buttons |= kActBits[i];

        auto axis = [&](SDL_GamepadAxis a, bool invert) {
            int v = SDL_GetGamepadAxis(g_gamepad, a);
            if (v > -dz && v < dz) return 0;
            v = std::clamp(v, -kStickMax, kStickMax);
            return invert ? -v : v;
        };
        int lx = axis(SDL_GAMEPAD_AXIS_LEFTX, false);
        int ly = axis(SDL_GAMEPAD_AXIS_LEFTY, true);  // SDL: down is positive; Horizon: up is positive
        int rx = axis(SDL_GAMEPAD_AXIS_RIGHTX, false);
        int ry = axis(SDL_GAMEPAD_AXIS_RIGHTY, true);
        if (g_swap_sticks.load(std::memory_order_relaxed)) {
            std::swap(lx, rx);
            std::swap(ly, ry);
        }
        if (g_invert_rx.load(std::memory_order_relaxed)) rx = -rx;
        if (g_invert_ry.load(std::memory_order_relaxed)) ry = -ry;
        p.lx = lx, p.ly = ly, p.rx = rx, p.ry = ry;
    }

    // Customizable Keyboard (from [keybinds] in config.ini) + Mouse Right-Stick Camera
    if (g_window && (SDL_GetWindowFlags(g_window) & SDL_WINDOW_INPUT_FOCUS)) {
        const bool* k = SDL_GetKeyboardState(nullptr);
        const bool alt_held = k[SDL_SCANCODE_LALT] || k[SDL_SCANCODE_RALT];
        auto act_down = [&](int act) -> bool {
            for (SDL_Scancode sc : g_keybinds[act]) {
                if (sc == SDL_SCANCODE_RETURN && alt_held) continue;
                if (sc == SDL_SCANCODE_ESCAPE && g_mouse_captured) continue;
                if (k[sc]) return true;
            }
            return false;
        };
        static const uint64_t kActBits[kPadBindCount] = {
            kA, kB, kX, kY, kL, kR, kZL, kZR, kPlus, kMinus, kStickL, kStickR,
            kUp, kDown, kLeft, kRight,
        };
        for (int i = 0; i < kPadBindCount; i++)
            if (act_down(i)) p.buttons |= kActBits[i];

        int kb_lx = (act_down(kActLStickRight) ? kStickMax : 0) - (act_down(kActLStickLeft) ? kStickMax : 0);
        int kb_ly = (act_down(kActLStickUp) ? kStickMax : 0) - (act_down(kActLStickDown) ? kStickMax : 0);
        if (kb_lx) p.lx = kb_lx;
        if (kb_ly) p.ly = kb_ly;

        int kb_rx = (act_down(kActRStickRight) ? kStickMax : 0) - (act_down(kActRStickLeft) ? kStickMax : 0);
        int kb_ry = (act_down(kActRStickUp) ? kStickMax : 0) - (act_down(kActRStickDown) ? kStickMax : 0);
        if (g_invert_rx.load(std::memory_order_relaxed)) kb_rx = -kb_rx;
        if (g_invert_ry.load(std::memory_order_relaxed)) kb_ry = -kb_ry;
        if (kb_rx) p.rx = kb_rx;
        if (kb_ry) p.ry = kb_ry;

        // Mouse camera look (when captured via F9 or holding Right Mouse Button)
        if (g_mouse_camera_enabled.load(std::memory_order_relaxed)) {
            SDL_MouseButtonFlags mb = SDL_GetMouseState(nullptr, nullptr);
            if (g_mouse_captured) {
                if (mb & SDL_BUTTON_LMASK) p.buttons |= kA;
                if (mb & SDL_BUTTON_RMASK) p.buttons |= kB;
                if (mb & SDL_BUTTON_MMASK) p.buttons |= kStickR;
            }
            if (g_mouse_captured || (mb & SDL_BUTTON_RMASK)) {
                const float gain = 2600.0f * (float(g_mouse_sensitivity.load(std::memory_order_relaxed)) / 100.0f);
                const float sx = g_invert_rx.load(std::memory_order_relaxed) ? -1.0f : 1.0f;
                const float sy = g_invert_ry.load(std::memory_order_relaxed) ? 1.0f : -1.0f;
                if (std::abs(g_mouse_dx) > 0.05f)
                    p.rx = std::clamp(int(g_mouse_dx * gain * sx), -kStickMax, kStickMax);
                if (std::abs(g_mouse_dy) > 0.05f)
                    p.ry = std::clamp(int(g_mouse_dy * gain * sy), -kStickMax, kStickMax);
            }
        }
    }
    // Exponentially decay accumulated mouse velocity so camera stops cleanly when mouse stops.
    g_mouse_dx *= 0.65f;
    g_mouse_dy *= 0.65f;
    if (std::abs(g_mouse_dx) < 0.05f) g_mouse_dx = 0.0f;
    if (std::abs(g_mouse_dy) < 0.05f) g_mouse_dy = 0.0f;

    std::lock_guard lk(g_pad_lock);
    g_pad = p;
}

void rumble(float strength) {
    g_rumble_target.store(std::clamp(strength, 0.0f, 1.0f), std::memory_order_relaxed);
    g_rumble_dirty.store(true, std::memory_order_relaxed);
}

void read_pad(PadState& p) {
    {
        std::lock_guard lk(g_pad_lock);
        p.buttons |= g_pad.buttons;
        if (g_pad.lx) p.lx = g_pad.lx;
        if (g_pad.ly) p.ly = g_pad.ly;
        if (g_pad.rx) p.rx = g_pad.rx;
        if (g_pad.ry) p.ry = g_pad.ry;
    }
    input_script(p);
}

// ---- audio: SDL3 stream, s16 stereo 48 kHz, fed from the queue of submitted buffers ----------------------------

namespace {
constexpr uint64_t kAudioBytesPerSec = 48000ull * 4ull;  // s16 stereo 48 kHz
struct Pending {
    const uint8_t* data;
    size_t size, pos;
    void* ctx;
};
AudioDone g_done = nullptr;
SDL_AudioStream* g_stream = nullptr;
std::mutex g_audio;
std::deque<Pending> g_pending;
size_t g_pending_bytes = 0;
std::deque<uint8_t> g_delay_ring;
std::atomic<uint32_t> g_audio_delay_ms{0};
std::atomic<uint64_t> g_audio_hw_latency_ns{10'000'000ull};

void SDLCALL audio_cb(void*, SDL_AudioStream* s, int additional, int) {
    uint8_t buf[4096];
    uint8_t in_buf[4096];
    while (additional > 0) {
        int n = std::min<int>(additional, sizeof buf);
        n &= ~3;  // align to stereo s16 frame (4 bytes)
        if (n <= 0) break;
        const size_t target_delay = size_t(g_audio_delay_ms.load(std::memory_order_relaxed)) * (kAudioBytesPerSec / 1000ull);
        int filled = 0;
        std::vector<void*> finished;
        {
            std::lock_guard lk(g_audio);
            auto pull_pending = [&](uint8_t* dst, int want) -> int {
                int got = 0;
                while (got < want && !g_pending.empty()) {
                    Pending& p = g_pending.front();
                    size_t take = std::min(size_t(want - got), p.size - p.pos);
                    std::memcpy(dst + got, p.data + p.pos, take);
                    got += int(take);
                    p.pos += take;
                    g_pending_bytes -= take;
                    if (p.pos == p.size) {
                        finished.push_back(p.ctx);
                        g_pending.pop_front();
                    }
                }
                return got;
            };

            if (target_delay == 0 && g_delay_ring.empty()) {
                filled = pull_pending(buf, n);
            } else {
                int pulled = pull_pending(in_buf, n);
                if (pulled < n) std::memset(in_buf + pulled, 0, size_t(n - pulled));
                g_delay_ring.insert(g_delay_ring.end(), in_buf, in_buf + n);

                // Smoothly converge ring size toward target_delay + n (capped at 500 ms).
                const size_t want_total = target_delay + size_t(n);
                if (g_delay_ring.size() < want_total) {
                    const size_t pad = (want_total - g_delay_ring.size()) & ~size_t(3);
                    g_delay_ring.insert(g_delay_ring.begin(), pad, 0);
                } else if (g_delay_ring.size() > want_total + 384) {
                    const size_t excess = std::min<size_t>((g_delay_ring.size() - want_total) & ~size_t(3), 768);
                    g_delay_ring.erase(g_delay_ring.begin(), g_delay_ring.begin() + ptrdiff_t(excess));
                }
                const size_t take = std::min<size_t>(size_t(n), g_delay_ring.size());
                for (size_t i = 0; i < take; i++) {
                    buf[i] = g_delay_ring.front();
                    g_delay_ring.pop_front();
                }
                filled = int(take);
            }
        }
        if (filled < n) std::memset(buf + filled, 0, size_t(n - filled));  // underrun: silence
        SDL_PutAudioStreamData(s, buf, n);
        for (void* ctx : finished) g_done(ctx);
        additional -= n;
    }
}
}  // namespace

bool audio_open(AudioDone done) {
    g_done = done;
    // Headless test runs (and NX_MUTE=1) are silent: no device, the callers pace themselves with a timer.
    if (headless() || std::getenv("NX_MUTE")) return false;
    SDL_AudioSpec spec{SDL_AUDIO_S16LE, 2, 48000};
    g_stream = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, audio_cb, nullptr);
    if (!g_stream) {
        log("audio: %s", SDL_GetError());
        return false;
    }
    SDL_AudioSpec dev_spec{};
    int dev_frames = 0;
    if (SDL_GetAudioDeviceFormat(SDL_GetAudioStreamDevice(g_stream), &dev_spec, &dev_frames) &&
        dev_frames > 0 && dev_spec.freq > 0) {
        uint64_t hw_ns = uint64_t(dev_frames) * 1'000'000'000ull / uint64_t(dev_spec.freq);
        g_audio_hw_latency_ns.store(hw_ns, std::memory_order_relaxed);
        log("audio: SDL3 playback ready (%d Hz, %d sample frames, ~%.1f ms hw period)", dev_spec.freq, dev_frames,
            double(hw_ns) / 1e6);
    }
    SDL_ResumeAudioStreamDevice(g_stream);
    return true;
}

bool audio_submit(const void* data, size_t bytes, void* ctx) {
    if (!g_stream) return false;
    std::lock_guard lk(g_audio);
    g_pending.push_back({static_cast<const uint8_t*>(data), bytes, 0, ctx});
    g_pending_bytes += bytes;
    return true;
}

void audio_set_delay_ms(uint32_t ms) {
    g_audio_delay_ms.store(std::min<uint32_t>(ms, 400u), std::memory_order_relaxed);
}

uint64_t audio_latency_ns() {
    if (!g_stream) return 0;
    uint64_t queued_bytes = 0;
    {
        std::lock_guard lk(g_audio);
        queued_bytes = g_pending_bytes + g_delay_ring.size();
    }
    int sdl_queued = SDL_GetAudioStreamQueued(g_stream);
    if (sdl_queued > 0) queued_bytes += uint64_t(sdl_queued);
    return g_audio_hw_latency_ns.load(std::memory_order_relaxed) +
           (queued_bytes * 1'000'000'000ull) / kAudioBytesPerSec;
}

uint32_t audio_queued() {
    std::lock_guard lk(g_audio);
    return uint32_t(g_pending.size());
}

void audio_pause(bool paused) {
    if (!g_stream) return;
    if (paused)
        SDL_PauseAudioStreamDevice(g_stream);
    else
        SDL_ResumeAudioStreamDevice(g_stream);
}

// ---- Vulkan (the system loader, through SDL) ------------------------------------------------------------------

void* vulkan_get_instance_proc_addr() {
    static void* gipa = [] {
        if (!SDL_Vulkan_LoadLibrary(nullptr)) {
            log_line(SDL_GetError());
            return static_cast<void*>(nullptr);
        }
        return reinterpret_cast<void*>(SDL_Vulkan_GetVkGetInstanceProcAddr());
    }();
    return gipa;
}

// The window system's surface extension (VK_KHR_xlib_surface, VK_KHR_wayland_surface, ...): SDL lists it next to
// VK_KHR_surface, which vk_bridge.cpp adds by itself.
const char* vulkan_surface_extension() {
    static const char* ext = [] {
        const char* found = "VK_KHR_xlib_surface";
        Uint32 n = 0;
        const char* const* names = SDL_Vulkan_GetInstanceExtensions(&n);
        for (Uint32 k = 0; names && k < n; k++)
            if (std::strcmp(names[k], VK_KHR_SURFACE_EXTENSION_NAME) != 0) found = names[k];
        log("platform: %s video driver, %s", SDL_GetCurrentVideoDriver(), found);
        return found;
    }();
    return ext;
}

int vulkan_create_surface(void* instance, void* native_window, uint64_t* surface, void* /*gipa: SDL's own*/) {
    VkSurfaceKHR s = VK_NULL_HANDLE;
    bool ok = false;
    run_on_main([&] {
        ok = native_window && SDL_Vulkan_CreateSurface(static_cast<SDL_Window*>(native_window),
                                                       static_cast<VkInstance>(instance), nullptr, &s);
        if (!ok) log("platform: SDL_Vulkan_CreateSurface: %s", SDL_GetError());
    });
    *surface = reinterpret_cast<uint64_t>(s);
    return ok ? VK_SUCCESS : VK_ERROR_INITIALIZATION_FAILED;
}

}  // namespace nx::plat

// ---- crash handler and entry ----------------------------------------------------------------------------------

namespace {

void crash_handler(int sig, siginfo_t* info, void* uc) {
    if ((sig == SIGSEGV || sig == SIGBUS) && nx::plat::write_watch_fault(info->si_addr)) return;  // write_watch.cpp
    const auto& m = static_cast<ucontext_t*>(uc)->uc_mcontext;
    Dl_info d{};
    uint64_t pc = uint64_t(m.gregs[REG_RIP]);
    dladdr(reinterpret_cast<void*>(pc), &d);
    nx::log("CRASH: signal %d at %s+%llx (%s), data address %llx", sig, d.dli_fname ? d.dli_fname : "?",
            (unsigned long long)(pc - uint64_t(d.dli_fbase)), d.dli_sname ? d.dli_sname : "?",
            (unsigned long long)uint64_t(info->si_addr));
    nx::CPU& c = nx::current_cpu();
    nx::log("  guest lr %s  sp %llx", nx::describe(c.x[30]).c_str(), (unsigned long long)c.x[31]);
    for (int k = 0; k < 32; k += 4)
        nx::log("  x%-2d %016llx %016llx %016llx %016llx", k, (unsigned long long)c.x[k], (unsigned long long)c.x[k + 1],
                (unsigned long long)c.x[k + 2], (unsigned long long)c.x[k + 3]);
    nx::backtrace(c);
    nx::log_recent_files();
    std::fflush(nullptr);
    signal(sig, SIG_DFL);
    raise(sig);
}

void game_thread() {
    try {
        nx::boot();
    } catch (const nx::LongJmp& j) {
        nx::fatal("longjmp to buffer %llx with no setjmp frame", (unsigned long long)j.buf);
    } catch (const std::exception& e) {
        nx::fatal("host exception: %s", e.what());
    }
}

}  // namespace

int main() {
    nx::plat::g_main_thread = pthread_self();
    nx::plat::load_config_ini();

    // The crash handler runs on its own stack: a guest stack overflow would leave it none.
    static std::vector<uint8_t> alt(1 << 20);
    stack_t ss{};
    ss.ss_sp = alt.data();
    ss.ss_size = alt.size();
    sigaltstack(&ss, nullptr);
    struct sigaction sa{};
    sa.sa_sigaction = crash_handler;
    sa.sa_flags = SA_SIGINFO | SA_ONSTACK;
    sigaction(SIGSEGV, &sa, nullptr);
    sigaction(SIGBUS, &sa, nullptr);
    sigaction(SIGILL, &sa, nullptr);
    sigaction(SIGFPE, &sa, nullptr);

    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMEPAD | SDL_INIT_AUDIO)) {
        std::fprintf(stderr, "SDL_Init: %s\n", SDL_GetError());
        return 1;
    }

    nx::plat::start_memory_guard();  // before anything can grow: a leak must never freeze the machine

    // The game on its own thread, with a big stack (recompiled calls nest deeply); the main thread keeps the event
    // loop.
    nx::plat::start_thread([](void*) { game_thread(); nx::plat::exit_process(0); }, nullptr, 64ull << 20);

    using namespace nx::plat;
    for (;;) {
        SDL_Event e;
        while (SDL_PollEvent(&e)) {
            switch (e.type) {
            case SDL_EVENT_QUIT:
                nx::log("platform: quit requested (window closed)");
                exit_process(0);
            case SDL_EVENT_WINDOW_MINIMIZED:
            case SDL_EVENT_WINDOW_HIDDEN:
                g_minimized = true;
                break;
            case SDL_EVENT_WINDOW_RESTORED:
            case SDL_EVENT_WINDOW_SHOWN:
                g_minimized = false;
                break;
            case SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED:
                g_pixel_w = uint32_t(e.window.data1), g_pixel_h = uint32_t(e.window.data2);
                break;
            case SDL_EVENT_GAMEPAD_ADDED:
                open_gamepad(e.gdevice.which);
                break;
            case SDL_EVENT_GAMEPAD_REMOVED:
                if (g_gamepad && e.gdevice.which == g_gamepad_id) {
                    close_gamepad();
                    open_gamepad();
                }
                break;
            case SDL_EVENT_MOUSE_MOTION:
                if (g_mouse_camera_enabled.load(std::memory_order_relaxed) &&
                    (g_mouse_captured || (e.motion.state & SDL_BUTTON_RMASK))) {
                    g_mouse_dx = std::clamp(g_mouse_dx + e.motion.xrel, -24.0f, 24.0f);
                    g_mouse_dy = std::clamp(g_mouse_dy + e.motion.yrel, -24.0f, 24.0f);
                }
                break;
            case SDL_EVENT_KEY_DOWN:
                if (e.key.repeat) break;
                if ((e.key.scancode == SDL_SCANCODE_F11 ||
                     (e.key.scancode == SDL_SCANCODE_RETURN && (e.key.mod & SDL_KMOD_ALT))) && g_window) {
                    bool next_fs = !(SDL_GetWindowFlags(g_window) & SDL_WINDOW_FULLSCREEN);
                    SDL_SetWindowFullscreen(g_window, next_fs);
                    set_title_toast(next_fs ? "Fullscreen: ON" : "Fullscreen: OFF");
                } else if (e.key.scancode == SDL_SCANCODE_F3) {
                    bool on = nx::nvn::present_toggle_fps();
                    set_title_toast(on ? "FPS Counter: ON" : "FPS Counter: OFF");
                } else if (e.key.scancode == SDL_SCANCODE_F4) {
                    bool stretch = nx::nvn::present_toggle_stretch();
                    set_title_toast(stretch ? "Aspect: Stretch" : "Aspect: 16:9 Letterbox");
                } else if (e.key.scancode == SDL_SCANCODE_F6) {
                    g_audio_muted = !g_audio_muted;
                    audio_pause(g_audio_muted);
                    set_title_toast(g_audio_muted ? "Audio: MUTED" : "Audio: ON");
                } else if (e.key.scancode == SDL_SCANCODE_F7) {
                    load_controls_from_config(data_root() + "/config.ini", true);
                    set_title_toast("Controls reloaded from config.ini");
                } else if (e.key.scancode == SDL_SCANCODE_F8) {
                    bool xbox = !g_gamepad_swap.load(std::memory_order_relaxed);
                    g_gamepad_swap.store(xbox, std::memory_order_relaxed);
                    std::swap(g_padbinds[kActA], g_padbinds[kActB]);
                    std::swap(g_padbinds[kActX], g_padbinds[kActY]);
                    set_title_toast(xbox ? "Gamepad Layout: Xbox / PS" : "Gamepad Layout: Nintendo");
                } else if (e.key.scancode == SDL_SCANCODE_F9 && g_window) {
                    g_mouse_captured = !g_mouse_captured;
                    SDL_SetWindowRelativeMouseMode(g_window, g_mouse_captured);
                    set_title_toast(g_mouse_captured ? "Mouse Camera: CAPTURED (Esc/F9 to release)" : "Mouse Camera: Released");
                } else if (e.key.scancode == SDL_SCANCODE_ESCAPE && g_mouse_captured && g_window) {
                    g_mouse_captured = false;
                    SDL_SetWindowRelativeMouseMode(g_window, false);
                    set_title_toast("Mouse Camera: Released");
                }
                break;
            default:
                break;
            }
        }
        std::deque<std::function<void()>> work;
        {
            std::lock_guard lk(g_main_lock);
            work.swap(g_main_work);
        }
        for (auto& fn : work) fn();
        tick_title_toast();
        maybe_reload_controls();
        sample_input();
        SDL_Delay(2);
    }
}
