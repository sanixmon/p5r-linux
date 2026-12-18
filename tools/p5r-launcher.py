#!/usr/bin/env python3
"""Persona 5 Royal (p5r-linux) — GTK4/Adwaita Desktop Launcher, Control Mapper, Mod & Save Manager."""

from __future__ import annotations

import ctypes
import datetime
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = Path(os.environ.get("NX_DATA_ROOT", str(ROOT / "private" / "p5r")))
CONFIG_PATH = DATA_ROOT / "config.ini"
MODS_DIR = DATA_ROOT / "mods"
USER_DIR = DATA_ROOT / "user"
BACKUPS_DIR = DATA_ROOT / "backups"
SPIRV_DIR = DATA_ROOT / "spirv"
ICON_PATH = ROOT / "games" / "p5r" / "icon" / "icon.png"
LAUNCH_SCRIPT = ROOT / "tools" / "p5r-linux.sh"
DEFAULT_NSP = Path(os.environ.get("NX_GAME_NSP", str(Path.home() / "Games/ROMs/Switch/p5r.nsp")))
DEFAULT_KEYS = Path(os.environ.get("NX_KEYS", str(Path.home() / "Games/ROMs/Switch/keys/prod.keys")))

DEFAULTS: dict[str, str] = {
    "resolution": "720p",
    "fullscreen": "0",
    "stretch": "0",
    "fsr": "1",
    "fsr_sharp": "0.2",
    "hud_1080": "1",
    "ultrawide": "0",
    "show_fps": "0",
    "preset": "balanced",
    "fps_cap": "30",
    "shadows": "1",
    "low_shadows": "1",
    "max_aniso": "4",
    "lod_bias": "0",
    "disable_bloom": "0",
    "no_crowd": "0",
    "dist_cull": "0",
    "dist_scale": "0.75",
    "gamepad_layout": "xbox",
    "vibration": "100",
    "deadzone": "7849",
    "mouse_camera": "1",
    "mouse_sensitivity": "100",
    "invert_rx": "0",
    "invert_ry": "0",
    "swap_sticks": "0",
    "language": "auto",
}

DEFAULT_KEYBINDS: dict[str, list[str]] = {
    "a": ["Space", "F"],
    "b": ["Left Shift", "Backspace"],
    "x": ["J", "X"],
    "y": ["K", "V"],
    "l": ["Q", ""],
    "r": ["E", ""],
    "zl": ["Z", "1"],
    "zr": ["C", "3"],
    "plus": ["Return", ""],
    "minus": ["Escape", "Tab"],
    "stick_l": ["Left Ctrl", ""],
    "stick_r": ["R", ""],
    "dpad_up": ["Up", ""],
    "dpad_down": ["Down", ""],
    "dpad_left": ["Left", ""],
    "dpad_right": ["Right", ""],
    "lstick_up": ["W", ""],
    "lstick_down": ["S", ""],
    "lstick_left": ["A", ""],
    "lstick_right": ["D", ""],
    "rstick_up": ["Keypad 8", ""],
    "rstick_down": ["Keypad 2", ""],
    "rstick_left": ["[", "Keypad 4"],
    "rstick_right": ["]", "Keypad 6"],
}

PADBIND_PRESETS: dict[str, dict[str, str]] = {
    "xbox": {
        "a": "south", "b": "east", "x": "west", "y": "north",
        "l": "lb", "r": "rb", "zl": "lt", "zr": "rt",
        "plus": "start", "minus": "back", "stick_l": "l3", "stick_r": "r3",
        "dpad_up": "dpup", "dpad_down": "dpdown", "dpad_left": "dpleft", "dpad_right": "dpright",
    },
    "nintendo": {
        "a": "east", "b": "south", "x": "north", "y": "west",
        "l": "lb", "r": "rb", "zl": "lt", "zr": "rt",
        "plus": "start", "minus": "back", "stick_l": "l3", "stick_r": "r3",
        "dpad_up": "dpup", "dpad_down": "dpdown", "dpad_left": "dpleft", "dpad_right": "dpright",
    },
}

ACTION_META: list[tuple[str, str, str, bool]] = [
    # (id, label, p5r_hint, has_gamepad_bind)
    ("a", "Confirm (A)", "Interact / Attack / Advance Dialogue", True),
    ("b", "Cancel (B)", "Back / Guard / Dash", True),
    ("x", "Action X", "Menu / Persona / Skill", True),
    ("y", "Action Y", "Gun / Rush / Party", True),
    ("l", "Shoulder L", "Third Eye / Prev Tab", True),
    ("r", "Shoulder R", "Cover / Sprint / Next Tab", True),
    ("zl", "Trigger ZL", "Map / Shortcut", True),
    ("zr", "Trigger ZR", "Assist / Fast Forward", True),
    ("plus", "Start (+)", "Pause / Menu / Skip Cutscene", True),
    ("minus", "Select (-)", "Log / Network / Sub-Menu", True),
    ("stick_l", "Left Stick Click (L3)", "Secondary Action", True),
    ("stick_r", "Right Stick Click (R3)", "Reset Camera Behind Joker", True),
    ("dpad_up", "D-Pad Up", "Menu Up / Direct Shortcut", True),
    ("dpad_down", "D-Pad Down", "Menu Down / Direct Shortcut", True),
    ("dpad_left", "D-Pad Left", "Menu Left / Prev", True),
    ("dpad_right", "D-Pad Right", "Menu Right / Next", True),
    ("lstick_up", "Move Forward (L-Stick Up)", "Walk / Run Up", False),
    ("lstick_down", "Move Back (L-Stick Down)", "Walk / Run Down", False),
    ("lstick_left", "Move Left (L-Stick Left)", "Walk / Run Left", False),
    ("lstick_right", "Move Right (L-Stick Right)", "Walk / Run Right", False),
    ("rstick_up", "Camera Up (R-Stick Up)", "Tilt Camera Up", False),
    ("rstick_down", "Camera Down (R-Stick Down)", "Tilt Camera Down", False),
    ("rstick_left", "Camera Left (R-Stick Left)", "Turn Camera Left", False),
    ("rstick_right", "Camera Right (R-Stick Right)", "Turn Camera Right", False),
]

PAD_INPUT_OPTIONS: list[tuple[str, str]] = [
    ("south", "South (Xbox A / PS ✕)"),
    ("east", "East (Xbox B / PS ○)"),
    ("west", "West (Xbox X / PS □)"),
    ("north", "North (Xbox Y / PS △)"),
    ("lb", "Left Shoulder (LB / L1)"),
    ("rb", "Right Shoulder (RB / R1)"),
    ("lt", "Left Trigger (LT / L2)"),
    ("rt", "Right Trigger (RT / R2)"),
    ("start", "Start / Options (+)"),
    ("back", "Back / Select / Share (-)"),
    ("guide", "Guide / Home"),
    ("l3", "Left Stick Click (L3)"),
    ("r3", "Right Stick Click (R3)"),
    ("dpup", "D-Pad Up"),
    ("dpdown", "D-Pad Down"),
    ("dpleft", "D-Pad Left"),
    ("dpright", "D-Pad Right"),
    ("none", "Unbound (None)"),
]
PAD_INPUT_LABELS = dict(PAD_INPUT_OPTIONS)

PRESETS: dict[str, dict[str, str]] = {
    "balanced": {
        "preset": "balanced", "resolution": "720p", "hud_1080": "1", "fsr": "1",
        "fps_cap": "30", "shadows": "1", "low_shadows": "1", "max_aniso": "4",
        "lod_bias": "0", "disable_bloom": "0", "no_crowd": "0", "dist_cull": "0",
    },
    "performance": {
        "preset": "performance", "resolution": "720p", "hud_1080": "0", "fsr": "1",
        "fps_cap": "30", "shadows": "1", "low_shadows": "1", "max_aniso": "2",
        "lod_bias": "0.5", "disable_bloom": "1", "no_crowd": "1", "dist_cull": "1", "dist_scale": "0.65",
    },
    "high": {
        "preset": "high", "resolution": "1080p", "hud_1080": "0", "fsr": "0",
        "fps_cap": "30", "shadows": "1", "low_shadows": "0", "max_aniso": "8",
        "lod_bias": "0", "disable_bloom": "0", "no_crowd": "0", "dist_cull": "0",
    },
    "60fps": {
        "preset": "60fps", "resolution": "720p", "hud_1080": "0", "fsr": "1",
        "fps_cap": "60", "shadows": "1", "low_shadows": "1", "max_aniso": "4",
        "lod_bias": "0", "disable_bloom": "0", "no_crowd": "0", "dist_cull": "0",
    },
}

LANGUAGES = [
    ("auto", "Automatic (System)"),
    ("en-US", "English"), ("es", "Español"), ("fr", "Français"), ("de", "Deutsch"),
    ("it", "Italiano"), ("ja", "日本語"), ("ko", "한국어"), ("zh-Hans", "简体中文"), ("zh-Hant", "繁體中文"),
]

RESOLUTIONS = [
    ("720p", "720p — Handheld (Recommended iGPU)"),
    ("1080p", "1080p — Docked Native"),
    ("540p", "540p — Low"),
    ("480p", "480p — Very Low"),
    ("360p", "360p — Ultra Low"),
]

ULTRAWIDE_MODES = [
    ("0", "Off (16:9)"),
    ("1", "Auto (Match Window)"),
    ("21:9", "21:9 Ultrawide"),
    ("32:9", "32:9 Super Ultrawide"),
]

ANISO_VALUES = ["1", "2", "4", "8", "16"]
LOD_VALUES = ["0", "0.5", "1.0"]

GDK_TO_SDL_NAME: dict[int, str] = {
    Gdk.KEY_space: "Space",
    Gdk.KEY_Return: "Return",
    Gdk.KEY_KP_Enter: "Keypad Enter",
    Gdk.KEY_Escape: "Escape",
    Gdk.KEY_BackSpace: "Backspace",
    Gdk.KEY_Tab: "Tab",
    Gdk.KEY_ISO_Left_Tab: "Tab",
    Gdk.KEY_Shift_L: "Left Shift",
    Gdk.KEY_Shift_R: "Right Shift",
    Gdk.KEY_Control_L: "Left Ctrl",
    Gdk.KEY_Control_R: "Right Ctrl",
    Gdk.KEY_Alt_L: "Left Alt",
    Gdk.KEY_Alt_R: "Right Alt",
    Gdk.KEY_Up: "Up",
    Gdk.KEY_Down: "Down",
    Gdk.KEY_Left: "Left",
    Gdk.KEY_Right: "Right",
    Gdk.KEY_Page_Up: "PageUp",
    Gdk.KEY_Page_Down: "PageDown",
    Gdk.KEY_Home: "Home",
    Gdk.KEY_End: "End",
    Gdk.KEY_Insert: "Insert",
    Gdk.KEY_Delete: "Delete",
    Gdk.KEY_bracketleft: "[",
    Gdk.KEY_bracketright: "]",
    Gdk.KEY_minus: "-",
    Gdk.KEY_equal: "=",
    Gdk.KEY_comma: ",",
    Gdk.KEY_period: ".",
    Gdk.KEY_slash: "/",
    Gdk.KEY_semicolon: ";",
    Gdk.KEY_apostrophe: "'",
    Gdk.KEY_grave: "`",
    Gdk.KEY_backslash: "\\",
    Gdk.KEY_KP_0: "Keypad 0", Gdk.KEY_KP_1: "Keypad 1", Gdk.KEY_KP_2: "Keypad 2",
    Gdk.KEY_KP_3: "Keypad 3", Gdk.KEY_KP_4: "Keypad 4", Gdk.KEY_KP_5: "Keypad 5",
    Gdk.KEY_KP_6: "Keypad 6", Gdk.KEY_KP_7: "Keypad 7", Gdk.KEY_KP_8: "Keypad 8",
    Gdk.KEY_KP_9: "Keypad 9",
    Gdk.KEY_KP_Up: "Keypad 8", Gdk.KEY_KP_Down: "Keypad 2",
    Gdk.KEY_KP_Left: "Keypad 4", Gdk.KEY_KP_Right: "Keypad 6",
    Gdk.KEY_KP_Add: "Keypad +", Gdk.KEY_KP_Subtract: "Keypad -",
    Gdk.KEY_KP_Multiply: "Keypad *", Gdk.KEY_KP_Divide: "Keypad /",
}


def gdk_keyval_to_sdl_name(keyval: int) -> str | None:
    if keyval in GDK_TO_SDL_NAME:
        return GDK_TO_SDL_NAME[keyval]
    if Gdk.KEY_F1 <= keyval <= Gdk.KEY_F12:
        return f"F{keyval - Gdk.KEY_F1 + 1}"
    uc = Gdk.keyval_to_unicode(keyval)
    if uc and 33 <= uc <= 126:
        ch = chr(uc)
        if "a" <= ch <= "z":
            return ch.upper()
        return ch
    name = Gdk.keyval_name(keyval)
    if name and len(name) == 1:
        return name.upper()
    return None


class SDL3GamepadPoller:
    """Lightweight ctypes bridge to libSDL3.so.0 for live controller detection & interactive button binding."""

    SDL_INIT_GAMEPAD = 0x00002000
    # SDL_GamepadButton enum values in SDL3
    BTN_MAP = [
        (0, "south"), (1, "east"), (2, "west"), (3, "north"),
        (4, "back"), (5, "guide"), (6, "start"),
        (7, "l3"), (8, "r3"), (9, "lb"), (10, "rb"),
        (11, "dpup"), (12, "dpdown"), (13, "dpleft"), (14, "dpright"),
    ]
    AXIS_LT = 4
    AXIS_RT = 5

    def __init__(self) -> None:
        self._sdl = None
        self._pad = None
        self._pad_id = 0
        self._pad_name = ""
        try:
            sdl = ctypes.CDLL("libSDL3.so.0")
            sdl.SDL_Init.argtypes = [ctypes.c_uint32]
            sdl.SDL_Init.restype = ctypes.c_bool
            sdl.SDL_Quit.argtypes = []
            sdl.SDL_PumpEvents.argtypes = []
            sdl.SDL_GetGamepads.argtypes = [ctypes.POINTER(ctypes.c_int)]
            sdl.SDL_GetGamepads.restype = ctypes.POINTER(ctypes.c_uint32)
            sdl.SDL_free.argtypes = [ctypes.c_void_p]
            sdl.SDL_OpenGamepad.argtypes = [ctypes.c_uint32]
            sdl.SDL_OpenGamepad.restype = ctypes.c_void_p
            sdl.SDL_CloseGamepad.argtypes = [ctypes.c_void_p]
            sdl.SDL_GamepadConnected.argtypes = [ctypes.c_void_p]
            sdl.SDL_GamepadConnected.restype = ctypes.c_bool
            sdl.SDL_GetGamepadName.argtypes = [ctypes.c_void_p]
            sdl.SDL_GetGamepadName.restype = ctypes.c_char_p
            sdl.SDL_GetGamepadButton.argtypes = [ctypes.c_void_p, ctypes.c_int]
            sdl.SDL_GetGamepadButton.restype = ctypes.c_bool
            sdl.SDL_GetGamepadAxis.argtypes = [ctypes.c_void_p, ctypes.c_int]
            sdl.SDL_GetGamepadAxis.restype = ctypes.c_int16
            if sdl.SDL_Init(self.SDL_INIT_GAMEPAD):
                self._sdl = sdl
        except OSError:
            self._sdl = None

    def refresh(self) -> str:
        if not self._sdl:
            return ""
        self._sdl.SDL_PumpEvents()
        if self._pad and not self._sdl.SDL_GamepadConnected(self._pad):
            self._sdl.SDL_CloseGamepad(self._pad)
            self._pad = None
            self._pad_id = 0
            self._pad_name = ""
        if not self._pad:
            n = ctypes.c_int(0)
            ids = self._sdl.SDL_GetGamepads(ctypes.byref(n))
            if ids and n.value > 0:
                pid = int(ids[0])
                pad = self._sdl.SDL_OpenGamepad(pid)
                if pad:
                    self._pad = pad
                    self._pad_id = pid
                    raw = self._sdl.SDL_GetGamepadName(pad)
                    self._pad_name = raw.decode("utf-8", errors="replace") if raw else "Gamepad"
            if ids:
                self._sdl.SDL_free(ids)
        return self._pad_name

    def poll_pressed_input(self) -> str | None:
        if not self._sdl:
            return None
        self.refresh()
        if not self._pad:
            return None
        for idx, code in self.BTN_MAP:
            if self._sdl.SDL_GetGamepadButton(self._pad, idx):
                return code
        if self._sdl.SDL_GetGamepadAxis(self._pad, self.AXIS_LT) > 14000:
            return "lt"
        if self._sdl.SDL_GetGamepadAxis(self._pad, self.AXIS_RT) > 14000:
            return "rt"
        return None

    def close(self) -> None:
        if not self._sdl:
            return
        if self._pad:
            self._sdl.SDL_CloseGamepad(self._pad)
            self._pad = None
        self._sdl.SDL_Quit()
        self._sdl = None


CSS = """
window, .background {
    background-color: #11090c;
    color: #f4efed;
}
headerbar {
    background-color: #180b0f;
    border-bottom: 1px solid rgba(230, 0, 18, 0.35);
}
.p5-hero {
    background: linear-gradient(135deg, #24090f 0%, #14080b 65%, #2a0a10 100%);
    border: 1px solid rgba(230, 0, 18, 0.45);
    border-radius: 12px;
    padding: 18px 20px;
}
.p5-title {
    font-size: 24px;
    font-weight: 900;
    letter-spacing: 1px;
    color: #ffffff;
}
.p5-sub {
    color: #c8b8bc;
    font-size: 13px;
}
.p5-pill {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 12px;
    color: #e6dcd9;
}
.p5-pill-ok {
    background-color: rgba(34, 197, 94, 0.14);
    border: 1px solid rgba(34, 197, 94, 0.38);
    color: #9bf6b8;
}
.p5-pill-warn {
    background-color: rgba(245, 158, 11, 0.15);
    border: 1px solid rgba(245, 158, 11, 0.40);
    color: #fde68a;
}
.p5-preset-btn {
    background-color: #1c0f13;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 10px;
    padding: 12px 14px;
    transition: all 140ms ease;
}
.p5-preset-btn:hover {
    background-color: #291218;
    border-color: rgba(230, 0, 18, 0.65);
}
.p5-preset-active {
    background-color: rgba(230, 0, 18, 0.22);
    border: 2px solid #e60012;
}
.p5-play-btn {
    background: linear-gradient(90deg, #d90012 0%, #ff1a2c 100%);
    color: #ffffff;
    font-size: 15px;
    font-weight: 900;
    letter-spacing: 0.8px;
    border-radius: 10px;
    padding: 12px 28px;
    border: none;
}
.p5-play-btn:hover {
    background: linear-gradient(90deg, #f00014 0%, #ff3344 100%);
}
.p5-footer {
    background-color: #160a0e;
    border-top: 1px solid rgba(230, 0, 18, 0.30);
    padding: 12px 18px;
}
switch:checked {
    background-color: #e60012;
}
.p5-icon {
    border-radius: 12px;
}
.p5-hotkey-box {
    background-color: #190d11;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    padding: 12px 16px;
}
.p5-kbd {
    background-color: #2b181e;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 5px;
    padding: 2px 7px;
    font-family: monospace;
    font-size: 12px;
    font-weight: 700;
    color: #ffccd0;
}
.p5-bind-btn {
    background-color: #231116;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 7px;
    padding: 4px 10px;
    min-width: 112px;
    font-family: monospace;
    font-weight: 700;
    font-size: 12px;
    color: #f4efed;
}
.p5-bind-btn:hover {
    border-color: rgba(230, 0, 18, 0.75);
    background-color: #32151c;
}
.p5-bind-listening {
    background-color: #e60012;
    border: 1px solid #ff6b76;
    color: #ffffff;
}
.p5-bind-empty {
    color: #847076;
    font-style: italic;
}
.p5-capture-bar {
    background-color: rgba(230, 0, 18, 0.20);
    border: 1px solid #e60012;
    border-radius: 10px;
    padding: 10px 14px;
}
.p5-seg-active {
    background-color: rgba(230, 0, 18, 0.25);
    border: 1px solid #e60012;
    color: #ffffff;
    font-weight: 700;
}
"""


def load_config() -> tuple[dict[str, str], dict[str, list[str]], dict[str, str], dict[str, str]]:
    cfg = dict(DEFAULTS)
    keybinds = {k: list(v) for k, v in DEFAULT_KEYBINDS.items()}
    padbinds = dict(PADBIND_PRESETS["xbox"])
    extra: dict[str, str] = {}
    if not CONFIG_PATH.exists():
        return cfg, keybinds, padbinds, extra

    section = ""
    raw_padbinds: dict[str, str] = {}
    for raw in CONFIG_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().lower()
        v = v.strip()
        if section == "keybinds":
            if k in keybinds:
                if v.lower() in ("", "none", "unbound"):
                    keybinds[k] = ["", ""]
                else:
                    parts = [p.strip() for p in v.split(",") if p.strip() and p.strip().lower() != "none"]
                    keybinds[k] = [parts[0] if len(parts) > 0 else "", parts[1] if len(parts) > 1 else ""]
        elif section == "padbinds":
            if k in padbinds:
                raw_padbinds[k] = v.lower()
        elif k in cfg:
            cfg[k] = v
        elif k.startswith("nx_"):
            extra[k] = v

    # Base padbinds follow gamepad_layout, overridden by any explicit [padbinds]
    base_layout = "xbox" if cfg["gamepad_layout"].lower() in ("xbox", "1", "pc", "ps", "playstation") else "nintendo"
    padbinds = dict(PADBIND_PRESETS[base_layout])
    for k, v in raw_padbinds.items():
        if v in PAD_INPUT_LABELS:
            padbinds[k] = v
    return cfg, keybinds, padbinds, extra


def save_config(
    cfg: dict[str, str],
    keybinds: dict[str, list[str]],
    padbinds: dict[str, str],
    extra: dict[str, str],
) -> None:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Persona 5 Royal (p5r-linux) Configuration",
        "# Managed by p5r-launcher (CLI NX_* env vars always override this file).",
        "# Hotkeys: F3=FPS, F4=Aspect/Stretch, F6=Mute, F7=Reload Controls, F8=Xbox/Nintendo, F9=Mouse Cam, F11=Fullscreen",
        "",
        "[display]",
        f"resolution = {cfg['resolution']}",
        f"fullscreen = {cfg['fullscreen']}",
        f"stretch = {cfg['stretch']}",
        f"fsr = {cfg['fsr']}",
        f"fsr_sharp = {cfg['fsr_sharp']}",
        f"hud_1080 = {cfg['hud_1080']}",
        f"ultrawide = {cfg['ultrawide']}",
        f"show_fps = {cfg['show_fps']}",
        "",
        "[graphics]",
        f"preset = {cfg['preset']}",
        f"fps_cap = {cfg['fps_cap']}",
        f"shadows = {cfg['shadows']}",
        f"low_shadows = {cfg['low_shadows']}",
        f"max_aniso = {cfg['max_aniso']}",
        f"lod_bias = {cfg['lod_bias']}",
        f"disable_bloom = {cfg['disable_bloom']}",
        f"no_crowd = {cfg['no_crowd']}",
        f"dist_cull = {cfg['dist_cull']}",
        f"dist_scale = {cfg['dist_scale']}",
        "",
        "[input]",
        f"gamepad_layout = {cfg['gamepad_layout']}",
        f"vibration = {cfg['vibration']}",
        f"deadzone = {cfg['deadzone']}",
        f"mouse_camera = {cfg['mouse_camera']}",
        f"mouse_sensitivity = {cfg['mouse_sensitivity']}",
        f"invert_rx = {cfg['invert_rx']}",
        f"invert_ry = {cfg['invert_ry']}",
        f"swap_sticks = {cfg['swap_sticks']}",
        "",
        "[keybinds]",
    ]
    for act, _, _, _ in ACTION_META:
        slots = [s for s in keybinds.get(act, ["", ""]) if s]
        lines.append(f"{act} = {', '.join(slots) if slots else 'none'}")

    lines.append("")
    lines.append("[padbinds]")
    for act, _, _, has_pad in ACTION_META:
        if has_pad:
            lines.append(f"{act} = {padbinds.get(act, 'none')}")

    lines.extend([
        "",
        "[system]",
        f"language = {cfg['language']}",
    ])
    if extra:
        lines.append("")
        lines.append("[advanced]")
        for k, v in sorted(extra.items()):
            lines.append(f"{k} = {v}")
    CONFIG_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def human_size(num_bytes: int) -> str:
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.1f} GB"


def dir_stats(path: Path) -> tuple[int, int]:
    count = 0
    total = 0
    if not path.exists():
        return 0, 0
    for p in path.rglob("*"):
        if p.is_file():
            count += 1
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return count, total


def install_mod_zip(zip_path: Path) -> str:
    MODS_DIR.mkdir(parents=True, exist_ok=True)
    mod_name = zip_path.stem.strip() or "CustomMod"
    mod_name = mod_name.lstrip("._") or "CustomMod"
    target_root = MODS_DIR / mod_name
    suffix = 1
    while target_root.exists():
        suffix += 1
        target_root = MODS_DIR / f"{mod_name}_{suffix}"
    target_romfs = target_root / "romfs"
    target_romfs.mkdir(parents=True, exist_ok=True)

    extracted = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = [p for p in Path(info.filename).parts if p not in ("", ".", "..", "/")]
            if not parts:
                continue
            lower_parts = [p.lower() for p in parts]
            if "romfs" in lower_parts:
                idx = lower_parts.index("romfs")
                rel_parts = parts[idx + 1 :]
            else:
                rel_parts = parts
            if not rel_parts:
                continue
            dest = target_romfs.joinpath(*rel_parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, dest.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted += 1
    if extracted == 0:
        shutil.rmtree(target_root, ignore_errors=True)
        raise ValueError("ZIP archive contained no extractable mod files.")
    return f"{target_root.name} ({extracted} files)"


class P5RLauncherWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, initial_tab: str = "play"):
        super().__init__(application=app, title="Persona 5 Royal — Linux Launcher")
        self.set_default_size(960, 700)
        self.set_size_request(800, 580)

        self.cfg, self.keybinds, self.padbinds, self.extra = load_config()
        self._syncing = False
        self._game_proc: subprocess.Popen | None = None
        self._preset_buttons: dict[str, Gtk.Button] = {}
        self._kb_buttons: dict[tuple[str, int], Gtk.Button] = {}
        self._pad_buttons: dict[str, Gtk.Button] = {}
        self._pad_combos: dict[str, Gtk.DropDown] = {}
        self._capture_kb: tuple[str, int] | None = None
        self._capture_pad: str | None = None
        self._pad_poller = SDL3GamepadPoller()
        self._pad_wait_release = False

        # Global key capture controller for Keyboard Mapper
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_capture_key_pressed)
        self.add_controller(key_ctrl)

        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.toast_overlay.set_child(root_box)

        # HeaderBar + ViewSwitcher
        header = Adw.HeaderBar()
        self.stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)
        root_box.append(header)

        # Build 4 pages
        self.stack.add_titled_with_icon(self._build_play_page(), "play", "Play", "media-playback-start-symbolic")
        self.stack.add_titled_with_icon(self._build_graphics_page(), "graphics", "Graphics", "video-display-symbolic")
        self.stack.add_titled_with_icon(self._build_controls_page(), "controls", "Controls", "input-gaming-symbolic")
        self.stack.add_titled_with_icon(self._build_mods_saves_page(), "mods", "Mods & Saves", "folder-saved-search-symbolic")

        if initial_tab in ("play", "graphics", "controls", "mods"):
            self.stack.set_visible_child_name(initial_tab)

        self.stack.set_vexpand(True)
        root_box.append(self.stack)

        # Footer action bar
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer.add_css_class("p5-footer")

        self.close_on_play = Gtk.CheckButton(label="Close launcher on launch")
        self.close_on_play.set_active(False)
        footer.append(self.close_on_play)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)

        save_btn = Gtk.Button(label="Save Config")
        save_btn.connect("clicked", self._on_save_clicked)
        footer.append(save_btn)

        self.play_btn = Gtk.Button(label="PLAY PERSONA 5 ROYAL")
        self.play_btn.add_css_class("p5-play-btn")
        self.play_btn.connect("clicked", self._on_play_clicked)
        footer.append(self.play_btn)

        root_box.append(footer)

        self._sync_widgets_from_cfg()
        self._refresh_mods()
        self._refresh_saves()

        # Poll connected gamepad status / capture button presses cleanly
        self._pad_timer_id = GLib.timeout_add(40, self._tick_gamepad_poller)
        self.connect("close-request", self._on_close_request)

    def _on_close_request(self, _win) -> bool:
        if self._pad_timer_id:
            GLib.source_remove(self._pad_timer_id)
            self._pad_timer_id = 0
        self._pad_poller.close()
        return False

    def _toast(self, text: str, timeout: int = 3) -> None:
        t = Adw.Toast(title=text)
        t.set_timeout(timeout)
        self.toast_overlay.add_toast(t)

    # ---- Page 1: Play & Presets -------------------------------------------------------------------

    def _build_play_page(self) -> Gtk.Widget:
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        clamp = Adw.Clamp(maximum_size=880, margin_top=18, margin_bottom=18, margin_start=18, margin_end=18)
        scroll.set_child(clamp)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        clamp.set_child(box)

        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        hero.add_css_class("p5-hero")

        if ICON_PATH.exists():
            icon_img = Gtk.Image.new_from_file(str(ICON_PATH))
            icon_img.set_pixel_size(88)
            icon_img.set_valign(Gtk.Align.CENTER)
            icon_img.add_css_class("p5-icon")
            hero.append(icon_img)

        hero_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        hero_text.set_hexpand(True)
        title = Gtk.Label(label="PERSONA 5 ROYAL", xalign=0)
        title.add_css_class("p5-title")
        subtitle = Gtk.Label(
            label="Linux x86_64 Native Static Recompilation • NVN → Vulkan • libvpx VP9",
            xalign=0,
            wrap=True,
        )
        subtitle.add_css_class("p5-sub")
        hero_text.append(title)
        hero_text.append(subtitle)

        self.status_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5, column_spacing=8, row_spacing=6)
        self._populate_status_pills()
        hero_text.append(self.status_flow)
        hero.append(hero_text)
        box.append(hero)

        preset_hdr = Gtk.Label(label="Performance & Visual Presets", xalign=0)
        preset_hdr.add_css_class("heading")
        box.append(preset_hdr)

        grid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
        preset_meta = [
            ("balanced", "Balanced (UHD 620)", "720p 3D + Crisp 1080p HUD • FSR 1.0 • 30 FPS"),
            ("performance", "Max Performance", "720p • No Crowd/Bloom • Dist Cull • Low Aniso"),
            ("high", "High Quality (1080p)", "Native 1080p Docked • Full Shadows • Aniso 8x"),
            ("60fps", "60 FPS Adaptive", "720p • Auto 30–60 FPS Pacing • FSR 1.0"),
        ]
        for idx, (pid, name, desc) in enumerate(preset_meta):
            btn = Gtk.Button()
            btn.add_css_class("p5-preset-btn")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            l1 = Gtk.Label(label=name, xalign=0)
            l1.add_css_class("heading")
            l2 = Gtk.Label(label=desc, xalign=0, wrap=True)
            l2.add_css_class("p5-sub")
            inner.append(l1)
            inner.append(l2)
            btn.set_child(inner)
            btn.connect("clicked", lambda _b, p=pid: self._apply_preset(p))
            self._preset_buttons[pid] = btn
            grid.attach(btn, idx % 2, idx // 2, 1, 1)
        box.append(grid)

        quick_group = Adw.PreferencesGroup(title="Quick Launch Options")
        self.q_fullscreen = Adw.SwitchRow(title="Start Fullscreen", subtitle="Also toggleable live with F11 or Alt+Enter")
        self.q_fullscreen.connect("notify::active", lambda w, _p: self._set_cfg("fullscreen", "1" if w.get_active() else "0", sync_other=True))
        quick_group.add(self.q_fullscreen)

        self.q_hud1080 = Adw.SwitchRow(title="Sharp 1080p HUD &amp; Text", subtitle="Renders UI/portraits at 1080p over 720p 3D (~2.3 ms on UHD 620)")
        self.q_hud1080.connect("notify::active", lambda w, _p: self._set_cfg("hud_1080", "1" if w.get_active() else "0", sync_other=True))
        quick_group.add(self.q_hud1080)

        self.q_fps = Adw.SwitchRow(title="On-Screen FPS Counter", subtitle="Also toggleable live with F3")
        self.q_fps.connect("notify::active", lambda w, _p: self._set_cfg("show_fps", "1" if w.get_active() else "0", sync_other=True))
        quick_group.add(self.q_fps)
        box.append(quick_group)

        hk_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hk_box.add_css_class("p5-hotkey-box")
        hk_title = Gtk.Label(label="Live Desktop Hotkeys", xalign=0)
        hk_title.add_css_class("heading")
        hk_box.append(hk_title)

        hk_grid = Gtk.Grid(column_spacing=18, row_spacing=6)
        hotkeys = [
            ("F3", "Toggle FPS Counter"),
            ("F4", "Letterbox ↔ Stretch"),
            ("F6", "Mute / Unmute Audio"),
            ("F7", "Reload Control Mapper Live"),
            ("F8", "Xbox/PS ↔ Nintendo Buttons"),
            ("F9", "Mouse Camera Capture (Esc releases)"),
            ("F11", "Toggle Fullscreen"),
        ]
        for i, (key, desc) in enumerate(hotkeys):
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=key)
            kl.add_css_class("p5-kbd")
            dl = Gtk.Label(label=desc, xalign=0)
            dl.add_css_class("p5-sub")
            row_box.append(kl)
            row_box.append(dl)
            hk_grid.attach(row_box, i % 2, i // 2, 1, 1)
        hk_box.append(hk_grid)
        box.append(hk_box)

        return scroll

    def _populate_status_pills(self) -> None:
        while (child := self.status_flow.get_first_child()) is not None:
            self.status_flow.remove(child)

        def add_pill(text: str, kind: str = "") -> None:
            lbl = Gtk.Label(label=text)
            lbl.add_css_class("p5-pill")
            if kind:
                lbl.add_css_class(kind)
            self.status_flow.append(lbl)

        add_pill("NSP Ready" if DEFAULT_NSP.exists() else "NSP Missing", "p5-pill-ok" if DEFAULT_NSP.exists() else "p5-pill-warn")
        add_pill("Keys Ready" if DEFAULT_KEYS.exists() else "Keys Missing", "p5-pill-ok" if DEFAULT_KEYS.exists() else "p5-pill-warn")

        spv_count = sum(1 for _ in SPIRV_DIR.glob("*.spv")) if SPIRV_DIR.exists() else 0
        add_pill(f"SPIR-V: {spv_count:,}")

        caches = list(DATA_ROOT.glob("pipelines_*.bin"))
        cache_sz = sum(p.stat().st_size for p in caches)
        add_pill(f"VK Cache: {human_size(cache_sz)}" if cache_sz else "VK Cache: Empty")

        active_mods = 0
        if MODS_DIR.exists():
            for d in MODS_DIR.iterdir():
                if d.is_dir() and not d.name.startswith((".", "_")):
                    active_mods += 1
        add_pill(f"Active Mods: {active_mods}")

    # ---- Page 2: Display & Graphics ---------------------------------------------------------------

    def _build_graphics_page(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()

        g_disp = Adw.PreferencesGroup(title="Display &amp; Upscaling")
        page.add(g_disp)

        self.w_res = Adw.ComboRow(title="Render Resolution")
        self.w_res.set_model(Gtk.StringList.new([lbl for _, lbl in RESOLUTIONS]))
        self.w_res.connect("notify::selected", lambda w, _p: self._set_cfg("resolution", RESOLUTIONS[w.get_selected()][0], mark_custom=True))
        g_disp.add(self.w_res)

        self.w_fullscreen = Adw.SwitchRow(title="Fullscreen on Startup")
        self.w_fullscreen.connect("notify::active", lambda w, _p: self._set_cfg("fullscreen", "1" if w.get_active() else "0", sync_other=True))
        g_disp.add(self.w_fullscreen)

        self.w_stretch = Adw.SwitchRow(title="Stretch to Fill Window", subtitle="Off keeps exact 16:9 aspect ratio with letterboxing")
        self.w_stretch.connect("notify::active", lambda w, _p: self._set_cfg("stretch", "1" if w.get_active() else "0"))
        g_disp.add(self.w_stretch)

        self.w_ultrawide = Adw.ComboRow(title="Hor+ Ultrawide", subtitle="Widens 3D camera while keeping UI 16:9")
        self.w_ultrawide.set_model(Gtk.StringList.new([lbl for _, lbl in ULTRAWIDE_MODES]))
        self.w_ultrawide.connect("notify::selected", lambda w, _p: self._set_cfg("ultrawide", ULTRAWIDE_MODES[w.get_selected()][0]))
        g_disp.add(self.w_ultrawide)

        self.w_hud1080 = Adw.SwitchRow(title="1080p Sharp HUD / Interface", subtitle="Upscale UI &amp; dialogue text to 1080p even in 720p mode")
        self.w_hud1080.connect("notify::active", lambda w, _p: self._set_cfg("hud_1080", "1" if w.get_active() else "0", sync_other=True, mark_custom=True))
        g_disp.add(self.w_hud1080)

        self.w_fsr = Adw.SwitchRow(title="AMD FSR 1.0 Super Resolution", subtitle="Single-pass EASU + RCAS sharpening when upscaling")
        self.w_fsr.connect("notify::active", lambda w, _p: self._set_cfg("fsr", "1" if w.get_active() else "0", mark_custom=True))
        g_disp.add(self.w_fsr)

        self.w_fsr_sharp = Adw.SpinRow.new_with_range(0.0, 2.0, 0.1)
        self.w_fsr_sharp.set_title("FSR Sharpness (Stops)")
        self.w_fsr_sharp.set_subtitle("0.0 = sharpest, 0.2 = default, 2.0 = softest")
        self.w_fsr_sharp.set_digits(1)
        self.w_fsr_sharp.connect("notify::value", lambda w, _p: self._set_cfg("fsr_sharp", f"{w.get_value():.1f}"))
        g_disp.add(self.w_fsr_sharp)

        self.w_show_fps = Adw.SwitchRow(title="Show FPS Counter")
        self.w_show_fps.connect("notify::active", lambda w, _p: self._set_cfg("show_fps", "1" if w.get_active() else "0", sync_other=True))
        g_disp.add(self.w_show_fps)

        g_gfx = Adw.PreferencesGroup(title="Graphics &amp; Performance")
        page.add(g_gfx)

        self.w_fps_cap = Adw.ComboRow(title="Frame Rate Target", subtitle="60 FPS uses automatic 30–60 pacing (no slow-motion)")
        self.w_fps_cap.set_model(Gtk.StringList.new(["30 FPS (Original Console Pace)", "60 FPS Adaptive (Experimental)"]))
        self.w_fps_cap.connect("notify::selected", lambda w, _p: self._set_cfg("fps_cap", "60" if w.get_selected() == 1 else "30", mark_custom=True))
        g_gfx.add(self.w_fps_cap)

        self.w_shadows = Adw.SwitchRow(title="Dynamic Shadows")
        self.w_shadows.connect("notify::active", lambda w, _p: self._set_cfg("shadows", "1" if w.get_active() else "0", mark_custom=True))
        g_gfx.add(self.w_shadows)

        self.w_low_shadows = Adw.SwitchRow(title="Half-Resolution Shadows", subtitle="Recommended for Intel UHD 620 integrated GPU")
        self.w_low_shadows.connect("notify::active", lambda w, _p: self._set_cfg("low_shadows", "1" if w.get_active() else "0", mark_custom=True))
        g_gfx.add(self.w_low_shadows)

        self.w_aniso = Adw.ComboRow(title="Max Anisotropic Filtering", subtitle="4x recommended on iGPU; 8x–16x on discrete GPU")
        self.w_aniso.set_model(Gtk.StringList.new([f"{v}x" for v in ANISO_VALUES]))
        self.w_aniso.connect("notify::selected", lambda w, _p: self._set_cfg("max_aniso", ANISO_VALUES[w.get_selected()], mark_custom=True))
        g_gfx.add(self.w_aniso)

        self.w_lod = Adw.ComboRow(title="3D Texture Mip LOD Bias", subtitle="Higher reduces texture bandwidth in heavy areas")
        self.w_lod.set_model(Gtk.StringList.new(["0.0 (Sharp)", "0.5 (Balanced)", "1.0 (Fast)"]))
        self.w_lod.connect("notify::selected", lambda w, _p: self._set_cfg("lod_bias", LOD_VALUES[w.get_selected()], mark_custom=True))
        g_gfx.add(self.w_lod)

        self.w_no_bloom = Adw.SwitchRow(title="Disable Bloom / Post-Processing", subtitle="Extra FPS in neon scenes &amp; battles")
        self.w_no_bloom.connect("notify::active", lambda w, _p: self._set_cfg("disable_bloom", "1" if w.get_active() else "0", mark_custom=True))
        g_gfx.add(self.w_no_bloom)

        self.w_no_crowd = Adw.SwitchRow(title="Remove Background Crowd NPCs", subtitle="Big boost in Shibuya &amp; station squares")
        self.w_no_crowd.connect("notify::active", lambda w, _p: self._set_cfg("no_crowd", "1" if w.get_active() else "0", mark_custom=True))
        g_gfx.add(self.w_no_crowd)

        self.w_dist_cull = Adw.SwitchRow(title="Distance Culling Boost", subtitle="Tightens far-object culling distance")
        self.w_dist_cull.connect("notify::active", lambda w, _p: self._set_cfg("dist_cull", "1" if w.get_active() else "0", mark_custom=True))
        g_gfx.add(self.w_dist_cull)

        self.w_dist_scale = Adw.SpinRow.new_with_range(0.40, 1.00, 0.05)
        self.w_dist_scale.set_title("Distance Cull Scale")
        self.w_dist_scale.set_digits(2)
        self.w_dist_scale.connect("notify::value", lambda w, _p: self._set_cfg("dist_scale", f"{w.get_value():.2f}", mark_custom=True))
        g_gfx.add(self.w_dist_scale)

        g_sys = Adw.PreferencesGroup(title="System &amp; Language")
        page.add(g_sys)

        self.w_lang = Adw.ComboRow(title="Text &amp; Subtitle Language")
        self.w_lang.set_model(Gtk.StringList.new([lbl for _, lbl in LANGUAGES]))
        self.w_lang.connect("notify::selected", lambda w, _p: self._set_cfg("language", LANGUAGES[w.get_selected()][0]))
        g_sys.add(self.w_lang)

        return page

    # ---- Page 3: Interactive Control Mapper -------------------------------------------------------

    def _build_controls_page(self) -> Gtk.Widget:
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        clamp = Adw.Clamp(maximum_size=880, margin_top=14, margin_bottom=18, margin_start=18, margin_end=18)
        scroll.set_child(clamp)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        clamp.set_child(root)

        # Top status & sub-mode switcher bar
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.pad_status_lbl = Gtk.Label(label="No Gamepad Detected (use dropdowns or plug in)", xalign=0)
        self.pad_status_lbl.add_css_class("p5-pill")
        top_bar.append(self.pad_status_lbl)

        sp = Gtk.Box()
        sp.set_hexpand(True)
        top_bar.append(sp)

        self.btn_mode_kb = Gtk.Button(label="Keyboard Mapper")
        self.btn_mode_kb.add_css_class("p5-seg-active")
        self.btn_mode_kb.connect("clicked", lambda _b: self._switch_mapper_view("kb"))
        self.btn_mode_pad = Gtk.Button(label="Gamepad Mapper")
        self.btn_mode_pad.connect("clicked", lambda _b: self._switch_mapper_view("pad"))
        self.btn_mode_tun = Gtk.Button(label="Sticks & Mouse")
        self.btn_mode_tun.connect("clicked", lambda _b: self._switch_mapper_view("tuning"))

        seg_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        seg_box.append(self.btn_mode_kb)
        seg_box.append(self.btn_mode_pad)
        seg_box.append(self.btn_mode_tun)
        top_bar.append(seg_box)
        root.append(top_bar)

        # Live Capture Banner (hidden until user clicks a binding button)
        self.capture_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.capture_bar.add_css_class("p5-capture-bar")
        self.capture_bar.set_visible(False)
        self.capture_lbl = Gtk.Label(label="Listening...", xalign=0)
        self.capture_lbl.set_hexpand(True)
        btn_clear_cap = Gtk.Button(label="Clear Slot")
        btn_clear_cap.connect("clicked", lambda _b: self._clear_active_capture())
        btn_cancel_cap = Gtk.Button(label="Cancel (Esc)")
        btn_cancel_cap.connect("clicked", lambda _b: self._cancel_capture())
        self.capture_bar.append(self.capture_lbl)
        self.capture_bar.append(btn_clear_cap)
        self.capture_bar.append(btn_cancel_cap)
        root.append(self.capture_bar)

        # Sub-stack for Keyboard Mapper | Gamepad Mapper | Sticks & Mouse Tuning
        self.mapper_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.mapper_stack.add_named(self._build_kb_mapper(), "kb")
        self.mapper_stack.add_named(self._build_pad_mapper(), "pad")
        self.mapper_stack.add_named(self._build_input_tuning(), "tuning")
        self.mapper_stack.set_visible_child_name("kb")
        root.append(self.mapper_stack)

        return scroll

    def _switch_mapper_view(self, name: str) -> None:
        self._cancel_capture()
        self.mapper_stack.set_visible_child_name(name)
        for btn, bid in ((self.btn_mode_kb, "kb"), (self.btn_mode_pad, "pad"), (self.btn_mode_tun, "tuning")):
            if bid == name:
                btn.add_css_class("p5-seg-active")
            else:
                btn.remove_css_class("p5-seg-active")

    def _build_kb_mapper(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        info = Gtk.Label(
            label="Click any Primary or Alt key slot, then press a key. Saves live to config.ini (reloads in-game automatically or via F7).",
            xalign=0,
            wrap=True,
        )
        info.add_css_class("p5-sub")
        info.set_hexpand(True)
        reset_btn = Gtk.Button(label="Reset Keyboard Defaults")
        reset_btn.connect("clicked", self._on_reset_kb_defaults)
        hdr.append(info)
        hdr.append(reset_btn)
        box.append(hdr)

        groups = [
            ("Face &amp; Combat Buttons", ["a", "b", "x", "y", "l", "r", "zl", "zr", "plus", "minus", "stick_l", "stick_r"]),
            ("Left Stick (Movement)", ["lstick_up", "lstick_down", "lstick_left", "lstick_right"]),
            ("Right Stick (Camera)", ["rstick_up", "rstick_down", "rstick_left", "rstick_right"]),
            ("D-Pad (Menus &amp; Shortcuts)", ["dpad_up", "dpad_down", "dpad_left", "dpad_right"]),
        ]
        meta_by_id = {m[0]: m for m in ACTION_META}

        for gtitle, ids in groups:
            grp = Adw.PreferencesGroup(title=gtitle)
            for act in ids:
                _, label, hint, _ = meta_by_id[act]
                row = Adw.ActionRow(
                    title=GLib.markup_escape_text(label),
                    subtitle=GLib.markup_escape_text(hint),
                )
                btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
                for slot in (0, 1):
                    b = Gtk.Button()
                    b.add_css_class("p5-bind-btn")
                    b.set_tooltip_text("Primary Key" if slot == 0 else "Secondary (Alt) Key")
                    b.connect("clicked", lambda _btn, a=act, s=slot: self._begin_kb_capture(a, s))
                    self._kb_buttons[(act, slot)] = b
                    btns.append(b)
                row.add_suffix(btns)
                grp.add(row)
            box.append(grp)

        return box

    def _build_pad_mapper(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        info = Gtk.Label(
            label="Click 'Listen' and press any controller button/trigger, or pick directly from the dropdown.",
            xalign=0,
            wrap=True,
        )
        info.add_css_class("p5-sub")
        info.set_hexpand(True)
        b_xbox = Gtk.Button(label="Xbox / PS Preset")
        b_xbox.connect("clicked", lambda _b: self._apply_pad_preset("xbox"))
        b_nin = Gtk.Button(label="Nintendo Preset")
        b_nin.connect("clicked", lambda _b: self._apply_pad_preset("nintendo"))
        hdr.append(info)
        hdr.append(b_xbox)
        hdr.append(b_nin)
        box.append(hdr)

        groups = [
            ("Face &amp; Shoulder Buttons", ["a", "b", "x", "y", "l", "r", "zl", "zr", "plus", "minus", "stick_l", "stick_r"]),
            ("D-Pad", ["dpad_up", "dpad_down", "dpad_left", "dpad_right"]),
        ]
        meta_by_id = {m[0]: m for m in ACTION_META}
        pad_labels = [lbl for _, lbl in PAD_INPUT_OPTIONS]

        for gtitle, ids in groups:
            grp = Adw.PreferencesGroup(title=gtitle)
            for act in ids:
                _, label, hint, _ = meta_by_id[act]
                row = Adw.ActionRow(
                    title=GLib.markup_escape_text(label),
                    subtitle=GLib.markup_escape_text(hint),
                )
                ctl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
                dd = Gtk.DropDown.new_from_strings(pad_labels)
                dd.connect("notify::selected", lambda w, _p, a=act: self._on_pad_dropdown_changed(a, w.get_selected()))
                self._pad_combos[act] = dd

                listen_btn = Gtk.Button(label="Listen")
                listen_btn.add_css_class("p5-bind-btn")
                listen_btn.set_tooltip_text("Click and press a button or trigger on your physical gamepad")
                listen_btn.connect("clicked", lambda _b, a=act: self._begin_pad_capture(a))
                self._pad_buttons[act] = listen_btn

                ctl.append(dd)
                ctl.append(listen_btn)
                row.add_suffix(ctl)
                grp.add(row)
            box.append(grp)

        return box

    def _build_input_tuning(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        g_pad = Adw.PreferencesGroup(title="Gamepad Sticks &amp; Rumble")
        self.w_layout = Adw.ComboRow(title="Default Face Button Layout", subtitle="Switching presets updates A/B/X/Y in Gamepad Mapper")
        self.w_layout.set_model(Gtk.StringList.new(["Xbox / PlayStation (South = Confirm A)", "Nintendo Switch (East = Confirm A)"]))
        self.w_layout.connect("notify::selected", lambda w, _p: self._on_layout_combo_changed(w.get_selected()))
        g_pad.add(self.w_layout)

        self.w_vib = Adw.SpinRow.new_with_range(0, 100, 5)
        self.w_vib.set_title("Vibration Strength (%)")
        self.w_vib.set_subtitle("0 disables controller rumble")
        self.w_vib.connect("notify::value", lambda w, _p: self._set_cfg("vibration", str(int(w.get_value()))))
        g_pad.add(self.w_vib)

        self.w_dz = Adw.SpinRow.new_with_range(0, 16000, 500)
        self.w_dz.set_title("Analog Stick Deadzone")
        self.w_dz.set_subtitle("Default: 7849 (~24%)")
        self.w_dz.connect("notify::value", lambda w, _p: self._set_cfg("deadzone", str(int(w.get_value()))))
        g_pad.add(self.w_dz)

        self.w_inv_rx = Adw.SwitchRow(title="Invert Camera X (Horizontal)")
        self.w_inv_rx.connect("notify::active", lambda w, _p: self._set_cfg("invert_rx", "1" if w.get_active() else "0"))
        g_pad.add(self.w_inv_rx)

        self.w_inv_ry = Adw.SwitchRow(title="Invert Camera Y (Vertical)")
        self.w_inv_ry.connect("notify::active", lambda w, _p: self._set_cfg("invert_ry", "1" if w.get_active() else "0"))
        g_pad.add(self.w_inv_ry)

        self.w_swap_sticks = Adw.SwitchRow(title="Swap Left &amp; Right Analog Sticks", subtitle="Southpaw / accessibility mode")
        self.w_swap_sticks.connect("notify::active", lambda w, _p: self._set_cfg("swap_sticks", "1" if w.get_active() else "0"))
        g_pad.add(self.w_swap_sticks)
        box.append(g_pad)

        g_kb = Adw.PreferencesGroup(title="Mouse Camera")
        self.w_mcam = Adw.SwitchRow(title="Mouse Right-Stick Camera", subtitle="Hold Right Mouse Button or press F9 to capture cursor")
        self.w_mcam.connect("notify::active", lambda w, _p: self._set_cfg("mouse_camera", "1" if w.get_active() else "0"))
        g_kb.add(self.w_mcam)

        self.w_msens = Adw.SpinRow.new_with_range(10, 400, 10)
        self.w_msens.set_title("Mouse Camera Sensitivity (%)")
        self.w_msens.connect("notify::value", lambda w, _p: self._set_cfg("mouse_sensitivity", str(int(w.get_value()))))
        g_kb.add(self.w_msens)
        box.append(g_kb)

        return box

    # ---- Control Mapper Interactive Logic ---------------------------------------------------------

    def _begin_kb_capture(self, act: str, slot: int) -> None:
        self._cancel_capture()
        self._capture_kb = (act, slot)
        btn = self._kb_buttons[(act, slot)]
        btn.add_css_class("p5-bind-listening")
        btn.set_label("Press key...")
        label = next(m[1] for m in ACTION_META if m[0] == act)
        slot_name = "Primary" if slot == 0 else "Alt"
        self.capture_lbl.set_label(f"Listening for {label} ({slot_name} Key) — press any key on your keyboard")
        self.capture_bar.set_visible(True)

    def _begin_pad_capture(self, act: str) -> None:
        self._cancel_capture()
        self._capture_pad = act
        self._pad_wait_release = self._pad_poller.poll_pressed_input() is not None
        btn = self._pad_buttons[act]
        btn.add_css_class("p5-bind-listening")
        btn.set_label("Press button...")
        label = next(m[1] for m in ACTION_META if m[0] == act)
        self.capture_lbl.set_label(f"Listening for {label} — press any button or trigger on your gamepad")
        self.capture_bar.set_visible(True)

    def _cancel_capture(self) -> None:
        if self._capture_kb is not None:
            self._kb_buttons[self._capture_kb].remove_css_class("p5-bind-listening")
            self._capture_kb = None
        if self._capture_pad is not None:
            self._pad_buttons[self._capture_pad].remove_css_class("p5-bind-listening")
            self._capture_pad = None
        self.capture_bar.set_visible(False)
        self._refresh_mapper_widgets()

    def _clear_active_capture(self) -> None:
        if self._capture_kb is not None:
            act, slot = self._capture_kb
            self.keybinds[act][slot] = ""
            save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
            self._cancel_capture()
            self._toast("Key slot cleared & saved")
        elif self._capture_pad is not None:
            act = self._capture_pad
            self.padbinds[act] = "none"
            save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
            self._cancel_capture()
            self._toast("Gamepad button unbound & saved")

    def _on_capture_key_pressed(self, _ctrl, keyval: int, _keycode: int, _state: Gdk.ModifierType) -> bool:
        if self._capture_kb is None and self._capture_pad is None:
            return False
        if keyval == Gdk.KEY_Escape:
            self._cancel_capture()
            return True
        if self._capture_kb is None:
            return False
        sdl_name = gdk_keyval_to_sdl_name(keyval)
        if not sdl_name:
            self._toast("Unsupported key — try another key")
            return True
        act, slot = self._capture_kb
        # Conflict check
        dups = [
            m[1] for m in ACTION_META
            if m[0] != act and sdl_name in self.keybinds.get(m[0], [])
        ]
        self.keybinds[act][slot] = sdl_name
        save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
        self._cancel_capture()
        if dups:
            self._toast(f"Bound '{sdl_name}' (also used by {dups[0]})")
        else:
            self._toast(f"Bound '{sdl_name}' & saved")
        return True

    def _tick_gamepad_poller(self) -> bool:
        name = self._pad_poller.refresh()
        if name:
            self.pad_status_lbl.set_label(f"Connected: {name}")
            self.pad_status_lbl.add_css_class("p5-pill-ok")
            self.pad_status_lbl.remove_css_class("p5-pill-warn")
        else:
            self.pad_status_lbl.set_label("No Gamepad Detected (use dropdowns or plug in)")
            self.pad_status_lbl.remove_css_class("p5-pill-ok")

        if self._capture_pad is not None:
            pressed = self._pad_poller.poll_pressed_input()
            if self._pad_wait_release:
                if pressed is None:
                    self._pad_wait_release = False
            elif pressed is not None:
                act = self._capture_pad
                dups = [m[1] for m in ACTION_META if m[3] and m[0] != act and self.padbinds.get(m[0]) == pressed]
                self.padbinds[act] = pressed
                save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
                self._cancel_capture()
                nice = PAD_INPUT_LABELS.get(pressed, pressed)
                if dups:
                    self._toast(f"Bound '{nice}' (also used by {dups[0]})")
                else:
                    self._toast(f"Bound '{nice}' & saved")
        return True

    def _on_pad_dropdown_changed(self, act: str, selected: int) -> None:
        if self._syncing or selected < 0 or selected >= len(PAD_INPUT_OPTIONS):
            return
        self.padbinds[act] = PAD_INPUT_OPTIONS[selected][0]
        save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
        self._refresh_mapper_widgets()

    def _apply_pad_preset(self, name: str) -> None:
        self._cancel_capture()
        self.cfg["gamepad_layout"] = name
        self.padbinds = dict(PADBIND_PRESETS[name])
        save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
        self._sync_widgets_from_cfg()
        self._toast(f"Gamepad preset applied: {'Xbox / PS' if name == 'xbox' else 'Nintendo'}")

    def _on_layout_combo_changed(self, selected: int) -> None:
        if self._syncing:
            return
        self._apply_pad_preset("xbox" if selected == 0 else "nintendo")

    def _on_reset_kb_defaults(self, _btn: Gtk.Button) -> None:
        self._cancel_capture()
        self.keybinds = {k: list(v) for k, v in DEFAULT_KEYBINDS.items()}
        save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
        self._refresh_mapper_widgets()
        self._toast("Keyboard bindings reset to defaults")

    def _refresh_mapper_widgets(self) -> None:
        prev = self._syncing
        self._syncing = True
        try:
            for (act, slot), btn in self._kb_buttons.items():
                if self._capture_kb == (act, slot):
                    continue
                val = self.keybinds.get(act, ["", ""])[slot]
                if val:
                    btn.set_label(val)
                    btn.remove_css_class("p5-bind-empty")
                else:
                    btn.set_label("—")
                    btn.add_css_class("p5-bind-empty")

            pad_codes = [c for c, _ in PAD_INPUT_OPTIONS]
            for act, dd in self._pad_combos.items():
                code = self.padbinds.get(act, "none")
                idx = pad_codes.index(code) if code in pad_codes else len(pad_codes) - 1
                dd.set_selected(idx)
                if self._capture_pad != act:
                    self._pad_buttons[act].set_label("Listen")
        finally:
            self._syncing = prev

    # ---- Page 4: Mods & Saves ---------------------------------------------------------------------

    def _build_mods_saves_page(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()

        self.mods_group = Adw.PreferencesGroup(
            title="LayeredFS Mod Manager",
            description=f"Folder: {GLib.markup_escape_text(str(MODS_DIR))}  (Switch Atmosphere romfs layout; applied alphabetically)",
        )
        mod_hdr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_install = Gtk.Button(label="Install .zip")
        btn_install.add_css_class("suggested-action")
        btn_install.connect("clicked", self._on_install_mod_clicked)
        btn_open_mods = Gtk.Button(label="Open Folder")
        btn_open_mods.connect("clicked", lambda _b: self._open_folder(MODS_DIR))
        btn_refresh_mods = Gtk.Button(icon_name="view-refresh-symbolic")
        btn_refresh_mods.connect("clicked", lambda _b: self._refresh_mods())
        mod_hdr_box.append(btn_install)
        mod_hdr_box.append(btn_open_mods)
        mod_hdr_box.append(btn_refresh_mods)
        self.mods_group.set_header_suffix(mod_hdr_box)
        page.add(self.mods_group)
        self._mod_rows: list[Gtk.Widget] = []

        self.saves_group = Adw.PreferencesGroup(
            title="Save Data &amp; Backups",
            description=f"Live saves: {GLib.markup_escape_text(str(USER_DIR))}",
        )
        save_hdr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_backup = Gtk.Button(label="Backup Saves Now")
        btn_backup.add_css_class("suggested-action")
        btn_backup.connect("clicked", self._on_backup_saves_clicked)
        btn_open_saves = Gtk.Button(label="Open Folder")
        btn_open_saves.connect("clicked", lambda _b: self._open_folder(USER_DIR))
        save_hdr_box.append(btn_backup)
        save_hdr_box.append(btn_open_saves)
        self.saves_group.set_header_suffix(save_hdr_box)
        page.add(self.saves_group)
        self._save_rows: list[Gtk.Widget] = []

        return page

    # ---- State Sync & Actions ---------------------------------------------------------------------

    def _set_cfg(self, key: str, value: str, *, sync_other: bool = False, mark_custom: bool = False) -> None:
        if self._syncing:
            return
        self.cfg[key] = value
        if mark_custom:
            self.cfg["preset"] = "custom"
            self._update_preset_highlight()
        if sync_other:
            self._sync_widgets_from_cfg()

    def _apply_preset(self, name: str) -> None:
        if name not in PRESETS:
            return
        self.cfg.update(PRESETS[name])
        self._sync_widgets_from_cfg()
        save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
        self._toast(f"Preset applied: {name.upper()}")

    def _update_preset_highlight(self) -> None:
        active = self.cfg.get("preset", "custom")
        for pid, btn in self._preset_buttons.items():
            if pid == active:
                btn.add_css_class("p5-preset-active")
            else:
                btn.remove_css_class("p5-preset-active")

    def _sync_widgets_from_cfg(self) -> None:
        self._syncing = True
        try:
            self._update_preset_highlight()
            is_fs = self.cfg["fullscreen"] == "1"
            is_hud = self.cfg["hud_1080"] == "1"
            is_fps = self.cfg["show_fps"] == "1"

            self.q_fullscreen.set_active(is_fs)
            self.w_fullscreen.set_active(is_fs)
            self.q_hud1080.set_active(is_hud)
            self.w_hud1080.set_active(is_hud)
            self.q_fps.set_active(is_fps)
            self.w_show_fps.set_active(is_fps)

            res_keys = [k for k, _ in RESOLUTIONS]
            r = self.cfg["resolution"].lower()
            if r == "1280x720":
                r = "720p"
            elif r == "1920x1080":
                r = "1080p"
            self.w_res.set_selected(res_keys.index(r) if r in res_keys else 0)

            self.w_stretch.set_active(self.cfg["stretch"] == "1")
            uw_keys = [k for k, _ in ULTRAWIDE_MODES]
            self.w_ultrawide.set_selected(uw_keys.index(self.cfg["ultrawide"]) if self.cfg["ultrawide"] in uw_keys else 0)

            self.w_fsr.set_active(self.cfg["fsr"] == "1")
            try:
                self.w_fsr_sharp.set_value(float(self.cfg["fsr_sharp"]))
            except ValueError:
                self.w_fsr_sharp.set_value(0.2)

            self.w_fps_cap.set_selected(1 if self.cfg["fps_cap"] == "60" else 0)
            self.w_shadows.set_active(self.cfg["shadows"] != "0")
            self.w_low_shadows.set_active(self.cfg["low_shadows"] != "0")
            self.w_aniso.set_selected(ANISO_VALUES.index(self.cfg["max_aniso"]) if self.cfg["max_aniso"] in ANISO_VALUES else 2)
            self.w_lod.set_selected(LOD_VALUES.index(self.cfg["lod_bias"]) if self.cfg["lod_bias"] in LOD_VALUES else 0)
            self.w_no_bloom.set_active(self.cfg["disable_bloom"] == "1")
            self.w_no_crowd.set_active(self.cfg["no_crowd"] == "1")
            self.w_dist_cull.set_active(self.cfg["dist_cull"] == "1")
            try:
                self.w_dist_scale.set_value(float(self.cfg["dist_scale"]))
            except ValueError:
                self.w_dist_scale.set_value(0.75)

            lang_keys = [k for k, _ in LANGUAGES]
            self.w_lang.set_selected(lang_keys.index(self.cfg["language"]) if self.cfg["language"] in lang_keys else 0)

            lay = self.cfg["gamepad_layout"].lower()
            self.w_layout.set_selected(0 if lay in ("xbox", "1", "pc", "ps", "playstation") else 1)
            self.w_vib.set_value(int(self.cfg["vibration"]) if self.cfg["vibration"].isdigit() else 100)
            self.w_dz.set_value(int(self.cfg["deadzone"]) if self.cfg["deadzone"].isdigit() else 7849)
            self.w_inv_rx.set_active(self.cfg["invert_rx"] == "1")
            self.w_inv_ry.set_active(self.cfg["invert_ry"] == "1")
            self.w_swap_sticks.set_active(self.cfg["swap_sticks"] == "1")
            self.w_mcam.set_active(self.cfg["mouse_camera"] != "0")
            self.w_msens.set_value(int(self.cfg["mouse_sensitivity"]) if self.cfg["mouse_sensitivity"].isdigit() else 100)
            self._refresh_mapper_widgets()
        finally:
            self._syncing = False

    def _refresh_mods(self) -> None:
        for r in self._mod_rows:
            self.mods_group.remove(r)
        self._mod_rows.clear()
        MODS_DIR.mkdir(parents=True, exist_ok=True)

        entries = sorted((p for p in MODS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")), key=lambda p: p.name.lstrip("_").lower())
        if not entries:
            row = Adw.ActionRow(
                title="No mods installed yet",
                subtitle="Click 'Install .zip' or drop Switch LayeredFS folders into mods/&lt;ModName&gt;/romfs/",
            )
            self.mods_group.add(row)
            self._mod_rows.append(row)
        else:
            for d in entries:
                enabled = not d.name.startswith("_")
                display = GLib.markup_escape_text(d.name.lstrip("_"))
                files, size = dir_stats(d)
                has_romfs = (d / "romfs").is_dir()
                row = Adw.ActionRow(
                    title=display,
                    subtitle=f"{files} files ({human_size(size)}) • {'romfs OK' if has_romfs else 'direct folder'}",
                )
                sw = Gtk.Switch(active=enabled, valign=Gtk.Align.CENTER)
                sw.connect("state-set", self._on_toggle_mod, d)
                del_btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER)
                del_btn.add_css_class("flat")
                del_btn.connect("clicked", lambda _b, path=d: self._delete_mod(path))
                row.add_suffix(sw)
                row.add_suffix(del_btn)
                self.mods_group.add(row)
                self._mod_rows.append(row)
        self._populate_status_pills()

    def _on_toggle_mod(self, _sw: Gtk.Switch, state: bool, path: Path) -> bool:
        base = path.name.lstrip("_")
        target = path.parent / (base if state else f"_{base}")
        if target != path and not target.exists():
            try:
                path.rename(target)
                self._toast(f"Mod '{base}' {'enabled' if state else 'disabled'}")
            except OSError as exc:
                self._toast(f"Rename failed: {exc}")
        GLib.idle_add(self._refresh_mods)
        return False

    def _delete_mod(self, path: Path) -> None:
        name = path.name.lstrip("_")
        dlg = Adw.AlertDialog(heading=f"Delete mod '{name}'?", body="This permanently removes the mod folder from disk.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("delete", "Delete")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def on_resp(_d, res):
            if res == "delete":
                shutil.rmtree(path, ignore_errors=True)
                self._toast(f"Deleted mod '{name}'")
                self._refresh_mods()

        dlg.connect("response", on_resp)
        dlg.present(self)

    def _on_install_mod_clicked(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title="Select Switch LayeredFS Mod Archive (.zip)")
        filt = Gtk.FileFilter()
        filt.set_name("ZIP Mod Archives (*.zip)")
        filt.add_pattern("*.zip")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(filt)
        dialog.set_filters(filters)

        def on_open(dlg, result):
            try:
                f = dlg.open_finish(result)
            except GLib.Error:
                return
            if not f or not f.get_path():
                return
            try:
                installed = install_mod_zip(Path(f.get_path()))
                self._toast(f"Installed mod: {installed}")
                self._refresh_mods()
            except Exception as exc:
                self._toast(f"Mod install failed: {exc}", timeout=5)

        dialog.open(self, None, on_open)

    def _refresh_saves(self) -> None:
        for r in self._save_rows:
            self.saves_group.remove(r)
        self._save_rows.clear()
        USER_DIR.mkdir(parents=True, exist_ok=True)
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)

        scount, ssize = dir_stats(USER_DIR)
        summary = Adw.ActionRow(
            title="Current Save Directory",
            subtitle=f"{scount} files ({human_size(ssize)})" if scount else "No save files created yet",
        )
        self.saves_group.add(summary)
        self._save_rows.append(summary)

        backups = sorted(BACKUPS_DIR.glob("p5r_saves_*.tar.gz"), reverse=True)
        if not backups:
            row = Adw.ActionRow(title="No backups yet", subtitle="Click 'Backup Saves Now' to archive private/p5r/user/")
            self.saves_group.add(row)
            self._save_rows.append(row)
        else:
            for b in backups[:10]:
                sz = human_size(b.stat().st_size)
                ts = datetime.datetime.fromtimestamp(b.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                row = Adw.ActionRow(title=GLib.markup_escape_text(b.name), subtitle=f"{ts} • {sz}")
                rest = Gtk.Button(label="Restore", valign=Gtk.Align.CENTER)
                rest.connect("clicked", lambda _btn, path=b: self._restore_backup(path))
                del_btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER)
                del_btn.add_css_class("flat")
                del_btn.connect("clicked", lambda _btn, path=b: self._delete_backup(path))
                row.add_suffix(rest)
                row.add_suffix(del_btn)
                self.saves_group.add(row)
                self._save_rows.append(row)

    def _on_backup_saves_clicked(self, _btn: Gtk.Button) -> None:
        scount, _ = dir_stats(USER_DIR)
        if scount == 0:
            self._toast("No save files to back up yet.")
            return
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        archive = BACKUPS_DIR / f"p5r_saves_{stamp}.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            tf.add(USER_DIR, arcname="user")
        self._toast(f"Backup created: {archive.name}")
        self._refresh_saves()

    def _restore_backup(self, archive: Path) -> None:
        dlg = Adw.AlertDialog(
            heading="Restore Save Backup?",
            body=f"Replace current saves in {USER_DIR} with {archive.name}?",
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("restore", "Restore")
        dlg.set_response_appearance("restore", Adw.ResponseAppearance.DESTRUCTIVE)

        def on_resp(_d, res):
            if res != "restore":
                return
            try:
                if USER_DIR.exists():
                    shutil.rmtree(USER_DIR)
                with tarfile.open(archive, "r:gz") as tf:
                    tf.extractall(path=DATA_ROOT, filter="data")
                self._toast(f"Restored {archive.name}")
                self._refresh_saves()
            except Exception as exc:
                self._toast(f"Restore failed: {exc}", timeout=5)

        dlg.connect("response", on_resp)
        dlg.present(self)

    def _delete_backup(self, archive: Path) -> None:
        try:
            archive.unlink()
            self._toast(f"Removed {archive.name}")
        except OSError as exc:
            self._toast(f"Delete failed: {exc}")
        self._refresh_saves()

    def _open_folder(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _on_save_clicked(self, _btn: Gtk.Button) -> None:
        save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
        self._toast(f"Saved {CONFIG_PATH.name} (live-reloads in-game)")

    def _on_play_clicked(self, _btn: Gtk.Button) -> None:
        save_config(self.cfg, self.keybinds, self.padbinds, self.extra)
        if not LAUNCH_SCRIPT.exists():
            self._toast(f"Missing {LAUNCH_SCRIPT}")
            return
        env = os.environ.copy()
        for k in ("NX_HANDHELD", "NX_RESOLUTION", "NX_FPS_CAP", "NX_HUD_1080", "NX_FSR", "NX_ULTRAWIDE"):
            env.pop(k, None)
        self._game_proc = subprocess.Popen([str(LAUNCH_SCRIPT), "--direct"], cwd=str(ROOT), env=env)
        if self.close_on_play.get_active():
            self.close()
            return
        self.play_btn.set_sensitive(False)
        self.play_btn.set_label("RUNNING PERSONA 5 ROYAL...")
        GLib.timeout_add(800, self._poll_game_proc)

    def _poll_game_proc(self) -> bool:
        if self._game_proc is None:
            return False
        rc = self._game_proc.poll()
        if rc is None:
            return True
        self._game_proc = None
        self.play_btn.set_sensitive(True)
        self.play_btn.set_label("PLAY PERSONA 5 ROYAL")
        self._populate_status_pills()
        self._refresh_saves()
        self._toast(f"Game exited (code {rc})")
        return False


class P5RLauncherApp(Adw.Application):
    def __init__(self, initial_tab: str = "play"):
        super().__init__(application_id="io.github.sanixmon.p5r_launcher", flags=Gio.ApplicationFlags.FLAGS_NONE)
        self._initial_tab = initial_tab

    def do_activate(self) -> None:
        style_mgr = Adw.StyleManager.get_default()
        style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)

        css = Gtk.CssProvider()
        css.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        win = self.props.active_window
        if not win:
            win = P5RLauncherWindow(self, initial_tab=self._initial_tab)
        else:
            win.stack.set_visible_child_name(self._initial_tab)
        win.present()


def main() -> int:
    initial_tab = "play"
    args = [sys.argv[0]]
    for a in sys.argv[1:]:
        if a in ("--controls", "--mapper"):
            initial_tab = "controls"
        elif a == "--graphics":
            initial_tab = "graphics"
        elif a == "--mods":
            initial_tab = "mods"
        else:
            args.append(a)
    app = P5RLauncherApp(initial_tab=initial_tab)
    return app.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
