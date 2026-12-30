"""Local settings, transcript files, and Windows sign-in integration."""

import ctypes
from datetime import datetime
import json
import os
import re
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
import winreg


THEMES = {"system": "Системная", "light": "Светлая", "dark": "Тёмная"}
CONFIG = Path(os.environ["LOCALAPPDATA"]) / "VoiceInput" / "settings.json"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "VoicInpuPC"
DEFAULT_HOTKEY = (1, 0x20)
DEFAULT_PHRASE = "Начать диктовку"
DEFAULT_STOP_PHRASE = "Закончить диктовку"
PHRASE_TOKEN = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)
PANEL_RANGES = {
    "panel_size": (80, 160, 100),
    "transparency": (0, 70, 0),
    "font_size": (13, 34, 18),
}


def phrase_words(text):
    return PHRASE_TOKEN.findall(text.casefold().replace("ё", "е"))


def before_command(text, command):
    """Return the transcript prefix when the final words match the command."""
    matches = list(PHRASE_TOKEN.finditer(text))
    tail = matches[-len(command):]
    if len(tail) != len(command) or not tail:
        return None
    heard = [word.group().casefold().replace("ё", "е") for word in tail]
    if command == phrase_words(DEFAULT_STOP_PHRASE) and heard[0] in ("закончи", "закончик"):
        # TinyASR can add a final consonant or drop the infinitive ending.
        heard[0] = command[0]
    if heard != command:
        return None
    return text[:tail[0].start()].rstrip(" ,;:–—-")


def valid_phrase(text):
    return isinstance(text, str) and len(text) <= 64 and 1 <= len(phrase_words(text)) <= 6


KEY_NAMES = {0x20: "Пробел", **{code: chr(code) for code in range(48, 58)},
             **{code: chr(code) for code in range(65, 91)},
             **{111 + index: f"F{index}" for index in range(1, 12)}}


def hotkey_label(shortcut):
    modifiers, key = shortcut
    names = [name for flag, name in ((2, "Ctrl"), (1, "Alt"), (4, "Shift")) if modifiers & flag]
    return " + ".join([*names, KEY_NAMES[key]])


def valid_hotkey(value):
    return (isinstance(value, (list, tuple)) and len(value) == 2
            and all(type(part) is int for part in value)
            and 1 <= value[0] <= 7 and value[1] in KEY_NAMES)


def default_history():
    buffer = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0:
        return Path(buffer.value) / "Голосовой ввод"
    return Path.home() / "Documents" / "Голосовой ввод"


def load_settings():
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    folder = data.get("history")
    theme = data.get("theme")
    shortcut = data.get("hotkey")
    phrase = data.get("wake_phrase", DEFAULT_PHRASE)
    stop_phrase = data.get("stop_phrase", DEFAULT_STOP_PHRASE)
    position = data.get("panel_position")
    if not (isinstance(position, list) and len(position) == 2
            and all(type(n) is int and abs(n) <= 100000 for n in position)):
        position = None
    panel = {}
    for key, (low, high, default) in PANEL_RANGES.items():
        value = data.get(key)
        panel[key] = value if type(value) is int and low <= value <= high else default
    return {
        **panel,
        "panel_position": position,
        "wake_enabled": data.get("wake_enabled") is True and valid_phrase(phrase),
        "wake_phrase": phrase.strip() if valid_phrase(phrase) else DEFAULT_PHRASE,
        "stop_phrase": stop_phrase.strip() if valid_phrase(stop_phrase) else DEFAULT_STOP_PHRASE,
        "hotkey": tuple(shortcut) if valid_hotkey(shortcut) else DEFAULT_HOTKEY,
        "history": folder if isinstance(folder, str) and Path(folder).is_absolute() else str(default_history()),
        "theme": theme if isinstance(theme, str) and theme in THEMES else "system",
        "enabled": data.get("enabled") is not False,
    }


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save_settings(settings):
    atomic_write(CONFIG, json.dumps(settings, ensure_ascii=False, indent=2) + "\n")


def save_transcript(folder, text):
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
    path = Path(folder) / f"{stamp}_{uuid4().hex[:8]}.txt"
    atomic_write(path, text + "\n")
    return path


def system_dark():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, RUN_NAME)[0])
    except FileNotFoundError:
        return False


def set_startup(enabled):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, access=winreg.KEY_SET_VALUE) as key:
        if enabled:
            launcher = os.environ.get("VOICEINPUT_LAUNCHER")
            command = [launcher or sys.executable]
            if not launcher and not getattr(sys, "frozen", False):
                interpreter = Path(sys.executable).with_name("pythonw.exe")
                if interpreter.is_file():
                    command[0] = str(interpreter)
                command.append(str(Path(__file__).with_name("voice_input.py")))
            command.append("--tray")
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(command))
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
