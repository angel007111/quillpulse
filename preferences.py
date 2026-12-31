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
from unicodedata import normalize

from localization import APP_NAME, LANGUAGES, system_language, tr
from speech_models import BY_LANGUAGE

THEMES = {"system": "Системная", "light": "Светлая", "dark": "Тёмная"}
CONFIG = Path(os.environ["LOCALAPPDATA"]) / "VoiceInput" / "settings.json"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "VoicInpuPC"
DEFAULT_HOTKEY = (1, 0x20)
DEFAULT_PHRASE = "Начать диктовку"
DEFAULT_STOP_PHRASE = "Закончить диктовку"
DEFAULT_COMMANDS = {
    "ru": {"wake_phrase": DEFAULT_PHRASE, "stop_phrase": DEFAULT_STOP_PHRASE},
    "en": {"wake_phrase": "Start dictation", "stop_phrase": "Stop dictation"},
    "uk": {"wake_phrase": "Почати диктування", "stop_phrase": "Закінчити диктування"},
    "fr": {"wake_phrase": "Démarrer la dictée", "stop_phrase": "Arrêter la dictée"},
    "de": {"wake_phrase": "Diktat starten", "stop_phrase": "Diktat beenden"},
}
EMPTY_COMMANDS = {"wake_phrase": "", "stop_phrase": ""}
PHRASE_TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
PANEL_RANGES = {
    "panel_size": (80, 160, 100),
    "transparency": (0, 70, 0),
    "font_size": (13, 34, 18),
}


def phrase_words(text):
    return PHRASE_TOKEN.findall(command_text(text))


def command_text(text):
    return normalize("NFC", text).casefold().replace("ё", "е").replace("’", "'")


def before_command(text, command):
    """Return the transcript prefix when the final words match the command."""
    if not command:
        return None
    matches = list(PHRASE_TOKEN.finditer(text))
    tail = matches[-len(command):]
    if len(tail) != len(command) or not tail:
        return None
    heard = [command_text(word.group()) for word in tail]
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
    return " + ".join([*names, tr(KEY_NAMES[key])])


def valid_hotkey(value):
    return (isinstance(value, (list, tuple)) and len(value) == 2
            and all(type(part) is int for part in value)
            and 1 <= value[0] <= 7 and value[1] in KEY_NAMES)


def default_history(legacy=False):
    buffer = ctypes.create_unicode_buffer(260)
    name = "Голосовой ввод" if legacy else APP_NAME
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0:
        return Path(buffer.value) / name
    return Path.home() / "Documents" / name


def load_commands(data):
    stored = data.get("commands")
    stored = stored if isinstance(stored, dict) else {}
    commands = {}
    for language in BY_LANGUAGE:
        if language not in DEFAULT_COMMANDS and language not in stored:
            continue
        defaults = DEFAULT_COMMANDS.get(language, EMPTY_COMMANDS)
        existing = stored.get(language, data if language == "ru" else {})
        existing = existing if isinstance(existing, dict) else {}
        commands[language] = {
            key: existing[key].strip() if valid_phrase(existing.get(key)) or existing.get(key) == "" else default
            for key, default in defaults.items()
        }
    return commands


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
    default_language = "ru" if data else system_language()
    ui_language = data.get("ui_language")
    if not isinstance(ui_language, str) or ui_language not in LANGUAGES:
        ui_language = default_language
    speech_language = data.get("speech_language")
    if not isinstance(speech_language, str) or speech_language not in BY_LANGUAGE:
        speech_language = default_language
    commands = load_commands(data)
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
        "ui_language": ui_language,
        "speech_language": speech_language,
        "commands": commands,
        "wake_enabled": data.get("wake_enabled") is True,
        "hotkey": tuple(shortcut) if valid_hotkey(shortcut) else DEFAULT_HOTKEY,
        "history": folder if isinstance(folder, str) and Path(folder).is_absolute() else str(default_history(legacy=bool(data))),
        "history_enabled": data.get("history_enabled") is not False,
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
