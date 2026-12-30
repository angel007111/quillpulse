"""Windows microphone capture, global hotkey, and Unicode text input."""

import ctypes as c
from ctypes import wintypes as w
from threading import Event, Thread

from localization import tr

SAMPLE_RATE = 16000
MAX_SECONDS = 120
MAX_BYTES = SAMPLE_RATE * MAX_SECONDS * 2

_user32 = c.WinDLL("user32", use_last_error=True)
_kernel32 = c.WinDLL("kernel32", use_last_error=True)
_winmm = c.WinDLL("winmm")
_pointer_uint = c.c_size_t


def _bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


class _WaveFormat(c.Structure):
    _pack_ = 1
    _fields_ = [
        ("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD),
        ("bytes_per_second", w.DWORD), ("alignment", w.WORD),
        ("bits", w.WORD), ("extra", w.WORD),
    ]


class _WaveHeader(c.Structure):
    _fields_ = [
        ("data", c.c_void_p), ("length", w.DWORD), ("recorded", w.DWORD),
        ("user", _pointer_uint), ("flags", w.DWORD), ("loops", w.DWORD),
        ("next", c.c_void_p), ("reserved", _pointer_uint),
    ]


_wave_open = _bind(_winmm, "waveInOpen", w.UINT, c.POINTER(w.HANDLE), w.UINT,
                  c.POINTER(_WaveFormat), _pointer_uint, _pointer_uint, w.DWORD)
_wave_error = _bind(_winmm, "waveInGetErrorTextW", w.UINT, w.UINT, w.LPWSTR, w.UINT)
_wave_prepare = _bind(_winmm, "waveInPrepareHeader", w.UINT, w.HANDLE, c.POINTER(_WaveHeader), w.UINT)
_wave_unprepare = _bind(_winmm, "waveInUnprepareHeader", w.UINT, w.HANDLE, c.POINTER(_WaveHeader), w.UINT)
_wave_add = _bind(_winmm, "waveInAddBuffer", w.UINT, w.HANDLE, c.POINTER(_WaveHeader), w.UINT)
_wave_start = _bind(_winmm, "waveInStart", w.UINT, w.HANDLE)
_wave_reset = _bind(_winmm, "waveInReset", w.UINT, w.HANDLE)
_wave_close = _bind(_winmm, "waveInClose", w.UINT, w.HANDLE)
_HEADER_SIZE = c.sizeof(_WaveHeader)
_BUFFER_BYTES = SAMPLE_RATE * 2 // 10
_DONE = 1


def audio_level(pcm):
    samples = memoryview(pcm)[-3200:].cast("h")
    peak = max((abs(n) for n in samples), default=0)
    return min(1.0, (peak / 11000) ** .65)


def _check_audio(code):
    if code:
        message = c.create_unicode_buffer(256)
        _wave_error(code, message, len(message))
        raise OSError(f"{message.value or tr('Ошибка аудиоустройства')} ({code})")


class Microphone:
    def __init__(self):
        self.handle = w.HANDLE()
        self.buffers = []
        self.cursor = 0
        self.pcm = bytearray()
        # WAVE_MAPPER selects the default capture device. Use its PCM conversion
        # so the audio handed to TinyASR is always 16 kHz, mono, signed 16-bit.
        audio_format = _WaveFormat(1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16, 0)
        _check_audio(_wave_open(c.byref(self.handle), 0xFFFFFFFF, c.byref(audio_format), 0, 0, 0))
        try:
            for _ in range(8):
                memory = c.create_string_buffer(_BUFFER_BYTES)
                header = _WaveHeader(c.addressof(memory), _BUFFER_BYTES)
                _check_audio(_wave_prepare(self.handle, c.byref(header), _HEADER_SIZE))
                self.buffers.append((header, memory))
                _check_audio(_wave_add(self.handle, c.byref(header), _HEADER_SIZE))
            _check_audio(_wave_start(self.handle))
        except Exception:
            self.stop()
            raise

    def _collect(self, reuse):
        for _ in self.buffers:
            header, memory = self.buffers[self.cursor]
            if not header.flags & _DONE:
                break
            available = min(header.recorded, _BUFFER_BYTES, MAX_BYTES - len(self.pcm))
            self.pcm.extend(memory[:available])
            self.cursor = (self.cursor + 1) % len(self.buffers)
            if reuse:
                header.recorded = 0
                _check_audio(_wave_add(self.handle, c.byref(header), _HEADER_SIZE))

    def poll(self):
        self._collect(reuse=True)
        return len(self.pcm) >= MAX_BYTES

    def stop(self):
        if self.handle:
            _check_audio(_wave_reset(self.handle))
            try:
                self._collect(reuse=False)
            finally:
                for header, _ in self.buffers:
                    _wave_unprepare(self.handle, c.byref(header), _HEADER_SIZE)
                _check_audio(_wave_close(self.handle))
                self.buffers.clear()
                self.handle = w.HANDLE()
        return bytes(self.pcm)


class _GuiThreadInfo(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("flags", w.DWORD), ("active", w.HWND),
        ("focus", w.HWND), ("capture", w.HWND), ("menu_owner", w.HWND),
        ("move_size", w.HWND), ("caret", w.HWND), ("caret_rect", w.RECT),
    ]


_foreground = _bind(_user32, "GetForegroundWindow", w.HWND)
_gui_info = _bind(_user32, "GetGUIThreadInfo", w.BOOL, w.DWORD, c.POINTER(_GuiThreadInfo))
_window_thread = _bind(_user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
_client_to_screen = _bind(_user32, "ClientToScreen", w.BOOL, w.HWND, c.POINTER(w.POINT))
_cursor_pos = _bind(_user32, "GetCursorPos", w.BOOL, c.POINTER(w.POINT))


def input_target():
    window = _foreground()
    if not window:
        return None
    process = w.DWORD()
    thread = _window_thread(window, c.byref(process))
    info = _GuiThreadInfo(c.sizeof(_GuiThreadInfo))
    if not thread or not _gui_info(thread, c.byref(info)) or not info.focus:
        return None
    if _foreground() != window:
        return None
    return window, info.focus, process.value


def caret_position():
    info = _GuiThreadInfo(c.sizeof(_GuiThreadInfo))
    point = w.POINT()
    if _gui_info(0, c.byref(info)) and info.caret:
        point.x, point.y = info.caret_rect.right, info.caret_rect.bottom
        if _client_to_screen(info.caret, c.byref(point)):
            return point.x, point.y
    _cursor_pos(c.byref(point))
    return point.x, point.y


class _MonitorInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


_monitor = _bind(_user32, "MonitorFromPoint", w.HANDLE, w.POINT, w.DWORD)
_monitor_info = _bind(_user32, "GetMonitorInfoW", w.BOOL, w.HANDLE, c.POINTER(_MonitorInfo))
_get_style = _bind(_user32, "GetWindowLongW", w.LONG, w.HWND, c.c_int)
_set_style = _bind(_user32, "SetWindowLongW", w.LONG, w.HWND, c.c_int, w.LONG)
_position = _bind(_user32, "SetWindowPos", w.BOOL, w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)


def place_panel(window, position, width, height):
    x, y = position
    info = _MonitorInfo(c.sizeof(_MonitorInfo))
    if _monitor_info(_monitor(w.POINT(x, y), 2), c.byref(info)):
        area = info.work
        x = max(area.left, min(x + 12, area.right - width))
        y = y + 14 if y + height + 14 <= area.bottom else max(area.top, y - height - 14)
    # Tool windows have no taskbar button. WS_EX_NOACTIVATE preserves the editor's focus.
    _set_style(window, -20, _get_style(window, -20) | 0x08000080)
    _position(window, -1, x, y, width, height, 0x0010)


class _MouseInput(c.Structure):
    _fields_ = [
        ("x", w.LONG), ("y", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
        ("time", w.DWORD), ("extra", _pointer_uint),
    ]


class _KeyboardInput(c.Structure):
    _fields_ = [
        ("key", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
        ("time", w.DWORD), ("extra", _pointer_uint),
    ]


class _InputData(c.Union):
    _fields_ = [("mouse", _MouseInput), ("keyboard", _KeyboardInput)]


class _Input(c.Structure):
    _fields_ = [("type", w.DWORD), ("data", _InputData)]


_send_input = _bind(_user32, "SendInput", w.UINT, w.UINT, c.POINTER(_Input), c.c_int)
_key_state = _bind(_user32, "GetAsyncKeyState", c.c_short, c.c_int)


def keys_released(trigger):
    return all(not (_key_state(key) & 0x8000) for key in (0x10, 0x11, 0x12, trigger, 0x5B, 0x5C))


def insert_text(text, target):
    if target is None or target != input_target():
        return False
    events = []
    encoded = text.encode("utf-16-le")
    for offset in range(0, len(encoded), 2):
        code = int.from_bytes(encoded[offset:offset + 2], "little")
        for flag in (4, 6):  # KEYEVENTF_UNICODE, then KEYEVENTF_UNICODE | KEYEVENTF_KEYUP
            events.append(_Input(1, _InputData(keyboard=_KeyboardInput(0, code, flag))))
    if not events:
        return True
    inputs = (_Input * len(events))(*events)
    return target == input_target() and _send_input(len(inputs), inputs, c.sizeof(_Input)) == len(inputs)


_register = _bind(_user32, "RegisterHotKey", w.BOOL, w.HWND, c.c_int, w.UINT, w.UINT)
_unregister = _bind(_user32, "UnregisterHotKey", w.BOOL, w.HWND, c.c_int)
_get_message = _bind(_user32, "GetMessageW", c.c_int, c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
_post_message = _bind(_user32, "PostThreadMessageW", w.BOOL, w.DWORD, w.UINT, w.WPARAM, w.LPARAM)
_thread_id = _bind(_kernel32, "GetCurrentThreadId", w.DWORD)
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012


class GlobalHotkey:
    def __init__(self, events, shortcut):
        self.events = events
        self.shortcut = shortcut
        self.thread_id = None
        self.ready = Event()
        self.thread = Thread(target=self._listen, daemon=True)
        self.thread.start()
        self.ready.wait()

    def _listen(self):
        modifiers, key = self.shortcut
        if not _register(None, 1, modifiers | 0x4000, key):  # MOD_NOREPEAT
            self.ready.set()
            return
        self.thread_id = _thread_id()
        self.ready.set()
        try:
            message = w.MSG()
            while _get_message(c.byref(message), None, 0, 0) > 0:
                if message.message == _WM_HOTKEY:
                    self.events.put(("toggle", (self, input_target(), caret_position())))
        finally:
            _unregister(None, 1)

    def close(self):
        if self.thread_id:
            _post_message(self.thread_id, _WM_QUIT, 0, 0)
            self.thread.join(timeout=1)
            self.thread_id = None


_mutex = _bind(_kernel32, "CreateMutexW", w.HANDLE, c.c_void_p, w.BOOL, w.LPCWSTR)
close_handle = _bind(_kernel32, "CloseHandle", w.BOOL, w.HANDLE)


def lock_instance():
    c.set_last_error(0)
    handle = _mutex(None, False, "Local\\VoicInpuPC.Dictation")
    if not handle:
        raise c.WinError(c.get_last_error())
    if c.get_last_error() == 183:
        close_handle(handle)
        return None
    return handle
