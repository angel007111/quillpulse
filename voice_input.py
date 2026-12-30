"""Offline Russian dictation for Windows."""

import argparse
import base64
from contextlib import closing
import json
import os
from pathlib import Path
from queue import Queue
import shutil
import subprocess
import sys
from threading import Event, Thread
import time
import wave

from av.error import FFmpegError
from PySide6.QtCore import QPoint, QTimer
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon

from audio_files import AUDIO_EXTENSIONS, FILTER, DecodeStatus, pcm_chunks
from desktop_ui import DARK, LIGHT, Launcher, Overlay, Settings, font
from preferences import (
    THEMES, before_command, hotkey_label, load_settings, phrase_words, save_settings, save_transcript,
    set_startup, startup_enabled, system_dark, valid_phrase,
)
from windows_io import (
    GlobalHotkey, MAX_SECONDS, Microphone, SAMPLE_RATE, audio_level, caret_position,
    close_handle, input_target, insert_text, keys_released, lock_instance,
)


ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
TITLE = "Голосовой ввод"
CHUNK_BYTES = SAMPLE_RATE * 2 * 4 // 10
BYTES_PER_SECOND = SAMPLE_RATE * 2


class WakeListener:
    """Keep only a short rolling session. Hand the live device to dictation on a match."""

    def __init__(self, engine, session, phrase):
        self.engine = engine
        self.session = session
        self.words = phrase_words(phrase)
        self.mic = Microphone()
        self.sent = 0
        self.pending = False
        self.engine.send("start", session)

    def poll(self):
        self.mic.poll()
        if self.pending:
            return
        audio = self.mic.pcm
        if self.sent >= 30 * BYTES_PER_SECOND:
            # Overlap covers a command straddling a session boundary.
            del audio[:self.sent - 5 * BYTES_PER_SECOND]
            self.engine.send("start", self.session)
            self.sent = 0
        if len(audio) - self.sent >= CHUNK_BYTES:
            self.engine.send("listen", self.session, bytes(audio[self.sent:]))
            self.sent = len(audio)
            self.pending = True

    def matched(self, words):
        self.pending = False
        tokens = [(token, word) for word in words for token in phrase_words(word["text"])]
        names = [name for name, _ in tokens]
        for end in range(len(names), len(self.words)-1, -1):
            if names[end-len(self.words):end] != self.words:
                continue
            # Partial timestamps can end in the middle of the last syllable.
            # Retain speech that TinyASR already heard after the command.
            cut = self.sent
            if end < len(tokens):
                boundary = max(tokens[end-1][1]["end"], tokens[end][1]["start"] - .1)
                cut = min(self.sent, int(boundary * SAMPLE_RATE) * 2)
            del self.mic.pcm[:cut]
            return True
        return False

    def close(self):
        self.engine.send("cancel", self.session)
        try:
            self.mic.stop()
        except OSError:
            pass


def start_worker():
    payload = Path(os.environ["VOICEINPUT_PAYLOAD"]) if "VOICEINPUT_PAYLOAD" in os.environ else ROOT
    bundled_node = payload / "runtime" / "node.exe"
    node = str(bundled_node) if bundled_node.is_file() else shutil.which("node.exe")
    if not node:
        raise RuntimeError("Локальный движок Node.js недоступен.")
    assets = payload / "assets"
    if not (assets / "en-ru-uk.tzf.gz").is_file():
        raise RuntimeError("Файлы модели отсутствуют. Проверьте папку assets.")
    script = Path(__file__).resolve().with_name("tinyasr-worker.cjs")
    return subprocess.Popen(
        [node, str(script), str(assets)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW,
    )


def send_pcm(worker, pcm, action="file", session=None):
    request = {"action": action, "id": session, "pcm": base64.b64encode(pcm).decode("ascii")}
    worker.stdin.write(json.dumps(request) + "\n")
    worker.stdin.flush()


class Engine:
    def __init__(self, events):
        self.worker = start_worker()
        self.requests = Queue()
        self.events = events
        self.closed = False
        Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        try:
            while line := self.worker.stdout.readline():
                reply = json.loads(line)
                kind = reply["type"]
                self.events.put((kind, reply if kind != "fatal" else reply.get("text")))
                if kind == "fatal":
                    return
                request = self.requests.get()
                if request is None:
                    return
                send_pcm(self.worker, *request)
                del request
            if not self.closed:
                self.events.put(("fatal", "Процесс TinyASR завершился. Перезапустите приложение."))
        except (OSError, ValueError, KeyError) as error:
            if not self.closed:
                self.events.put(("fatal", str(error)))
        finally:
            self.close()
            self.worker.stdin.close()
            self.worker.stdout.close()
            self.worker.wait()

    def send(self, action, session, pcm=b""):
        self.requests.put((pcm, action, session))

    def close(self):
        if not self.closed:
            self.closed = True
            self.requests.put(None)
            if self.worker.poll() is None:
                self.worker.terminate()


class AudioFileJob:
    def __init__(self, path, events):
        self.path = path
        self.events = events
        self.cancelled = Event()
        self.worker = None
        self.decode_status = DecodeStatus()

    def start(self):
        Thread(target=self.run, daemon=True).start()

    def cancel(self):
        self.cancelled.set()
        worker = self.worker
        if worker and worker.poll() is None:
            worker.terminate()

    def run(self):
        event = "audio_error"
        result = "Не удалось распознать аудиофайл."
        try:
            with closing(pcm_chunks(self.path, self.decode_status)) as chunks:
                # Check that the selected file actually decodes before loading another model.
                first = next(chunks, b"")
                if not first:
                    raise ValueError("В файле нет читаемых аудиофрагментов.")
                if self.cancelled.is_set():
                    return
                with start_worker() as worker:
                    self.worker = worker
                    try:
                        if self.cancelled.is_set():
                            worker.terminate()
                            return
                        self.read_reply("ready")
                        self.request("file_start", "started")
                        self.request("file_push", "accepted", first)
                        total = len(first)
                        for chunk in chunks:
                            if self.cancelled.is_set():
                                return
                            self.request("file_push", "accepted", chunk)
                            total += len(chunk)
                            self.events.put(("audio_progress", (self, total // BYTES_PER_SECOND)))
                        result = self.request("file_finish", "result")["text"]
                        event = "audio_done"
                    finally:
                        worker.stdin.close()
        except FFmpegError:
            result = "Не удалось прочитать аудиофайл. Проверьте его формат и целостность."
        except (OSError, ValueError, RuntimeError) as error:
            result = str(error)
        finally:
            self.worker = None
        if not self.cancelled.is_set():
            self.events.put((event, (self, result)))

    def request(self, action, expected, pcm=b""):
        send_pcm(self.worker, pcm, action)
        return self.read_reply(expected)

    def read_reply(self, expected):
        line = self.worker.stdout.readline()
        if not line:
            raise RuntimeError("Движок распознавания завершился до окончания обработки файла.")
        reply = json.loads(line)
        if reply["type"] != expected:
            raise RuntimeError(reply.get("text", "Ошибка распознавания аудиофайла."))
        return reply


class Dictation:
    def __init__(self, start_hidden=False):
        self.events = Queue()
        self.settings = load_settings()
        self.state = "loading"
        self.engine = None
        self.microphone = None
        self.audio_job = None
        self.selecting_audio = False
        self.listener = None
        self.listener_problem = ""
        self.listener_retry_at = 0.0
        self.target = None
        self.session = 0
        self.preview = ""
        self.last_text = ""
        self.note = "Загрузка модели…"
        self.theme_checked = 0
        self.command_test = None
        self.test_timeout = QTimer(singleShot=True)
        self.test_timeout.timeout.connect(self.command_test_expired)
        self.main = Launcher(self)
        self.panel = Overlay(self)
        self.panel.moved.connect(self.pin_panel)
        self.options = Settings(self)
        self.tray = QSystemTrayIcon(QApplication.windowIcon())
        self.menu = QMenu()
        self.menu.addAction("Голосовой ввод", self.main.reveal)
        self.menu.addAction("Настройки", self.show_settings)
        self.open_audio_action = self.menu.addAction("Распознать аудиофайл…", self.choose_audio_file)
        self.toggle_action = self.menu.addAction("Отключить диктовку", self.options.enabled.click)
        self.wake_action = self.menu.addAction("Голосовая активация", self.options.wake.click)
        self.wake_action.setCheckable(True)
        self.menu.addSeparator()
        self.menu.addAction("Выход", QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()
        self.apply_theme()
        try:
            self.options.startup.setChecked(startup_enabled())
        except OSError as error:
            self.options.message(str(error))
        self.hotkey = GlobalHotkey(self.events, self.settings["hotkey"])
        if not self.hotkey.thread_id:
            self.options.message("Комбинация занята. Нажмите на неё и выберите другую.")
            self.options.reveal()
        try:
            self.engine = Engine(self.events)
        except (OSError, RuntimeError) as error:
            self.set_state("unavailable", str(error))
            self.panel.present(caret_position())
        self.refresh()
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(25)
        if not start_hidden or not QSystemTrayIcon.isSystemTrayAvailable():
            self.main.show()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.main.reveal()

    def minimize(self):
        self.options.hide()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.main.hide()
        else:
            self.main.showMinimized()

    def show_settings(self):
        if self.command_test:
            self.options.reveal()
            return
        if self.state == "recording":
            self.stop_recording(insert=False)
        self.target = None
        self.panel.hide()
        self.options.adjustSize()
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        center = self.main.geometry().center() if self.main.isVisible() else QCursor.pos()
        if self.main.isVisible():
            area = self.main.screen().availableGeometry()
        x = max(area.left(), min(center.x()-self.options.width()//2, area.right()-self.options.width()))
        y = max(area.top(), min(center.y()-self.options.height()//2, area.bottom()-self.options.height()))
        self.options.move(x, y)
        self.options.reveal()

    def save_preference(self, key, value):
        new = {**self.settings, key: value}
        try:
            save_settings(new)
        except OSError as error:
            self.options.message(f"Не удалось сохранить настройки. {error}")
            return False
        self.settings = new
        return True

    def pin_panel(self, position):
        self.save_preference("panel_position", position)
        self.options.set_placement(self.settings["panel_position"])
        self.panel.configure(self.settings)
        self.options.example.configure(self.settings)
        if self.options.example.isVisible() and position is None:
            self.options.show_example()

    def panel_setting(self, key, value):
        if self.settings[key] == value:
            return
        if not self.save_preference(key, value):
            slider = self.options.sliders[key]
            slider.setValue(self.settings[key])
            return
        self.panel.configure(self.settings)
        self.options.example.configure(self.settings)

    def change_shortcut(self, shortcut):
        field = self.options.key
        if shortcut == self.hotkey.shortcut and self.hotkey.thread_id:
            field.end()
            return
        candidate = GlobalHotkey(self.events, shortcut)
        if not candidate.thread_id:
            self.options.message(f"{hotkey_label(shortcut)} недоступна. Выберите другую комбинацию.")
            return
        if not self.save_preference("hotkey", shortcut):
            candidate.close()
            return
        self.hotkey.close()
        self.hotkey = candidate
        field.shortcut = shortcut
        field.end()
        self.refresh()

    def change_theme(self, theme):
        if not self.save_preference("theme", theme):
            for choice in self.options.group.buttons():
                choice.setChecked(choice.text() == THEMES[self.settings["theme"]])
        self.apply_theme()

    def apply_theme(self):
        selection = self.settings["theme"]
        dark = system_dark() if selection == "system" else selection == "dark"
        self.theme_checked = time.monotonic()
        palette = DARK if dark else LIGHT
        if getattr(self, "colors", None) is palette:
            return
        self.colors = palette
        for surface in (self.main, self.panel):
            surface.colors = palette
            surface.update()
        self.options.apply_palette(palette)
        self.menu.setStyleSheet("""
            QMenu { background: %(sheet)s; color: %(ink)s; padding: 5px; border: 1px solid %(line)s; }
            QMenu::item { padding: 7px 14px; border-radius: 9px; }
            QMenu::item:selected { background: %(soft)s; }
        """ % palette)

    def choose_folder(self):
        current = Path(self.settings["history"])
        folder = QFileDialog.getExistingDirectory(self.options, "Папка истории",
                                                  str(current if current.is_dir() else current.parent))
        if folder and self.save_preference("history", str(Path(folder))):
            self.options.set_folder(self.settings["history"])

    def open_folder(self):
        try:
            path = Path(self.settings["history"])
            path.mkdir(parents=True, exist_ok=True)
            os.startfile(path)
        except OSError as error:
            self.options.message(f"Не удалось открыть папку. {error}")

    def choose_audio_file(self):
        if self.command_test or self.selecting_audio or self.state not in ("idle", "recording"):
            return
        self.selecting_audio = True
        self.sync_listener()
        self.refresh()
        try:
            path, _ = QFileDialog.getOpenFileName(None, "Выберите аудиофайл", "", FILTER)
        finally:
            self.selecting_audio = False
        if not path or self.state not in ("idle", "recording"):
            self.sync_listener()
            self.refresh()
            return
        self.open_audio_file(Path(path), self.panel.position or caret_position())

    def open_audio_file(self, path, position):
        if path.suffix.casefold() not in AUDIO_EXTENSIONS:
            self.panel.display("", "idle", "Выберите аудиофайл поддерживаемого формата.", True)
            self.panel.present(position)
            self.sync_listener()
            return
        if self.microphone:
            self.cancel_recording()
        self.preview = ""
        self.target = None
        self.panel.elapsed = 0
        self.panel.levels = [0]*11
        self.audio_job = AudioFileJob(path, self.events)
        self.set_state("file", "Распознаю аудиофайл…")
        self.panel.present(position)
        self.audio_job.start()

    def handle_audio_event(self, kind, value):
        job, result = value
        if job is not self.audio_job:
            return
        if kind == "audio_progress":
            self.set_state("file", f"Обработано {result // 60:02d}:{result % 60:02d} аудио…")
            return
        self.audio_job = None
        if kind == "audio_done" and result:
            self.finish_text(result, from_file=True, skipped_audio=bool(job.decode_status.skipped_packets))
        else:
            note = result if kind == "audio_error" else "В аудиофайле речь не обнаружена."
            self.set_state("idle", note)

    def change_autostart(self, enabled):
        try:
            set_startup(enabled)
        except OSError as error:
            self.options.startup.setChecked(not enabled)
            self.options.message(f"Не удалось изменить автозапуск. {error}")

    def change_enabled(self, enabled):
        if not self.save_preference("enabled", enabled):
            self.options.enabled.setChecked(not enabled)
            return
        if not enabled:
            self.cancel_command_test()
            self.target = None
            if self.state == "recording":
                self.dismiss()
        self.sync_listener()
        self.refresh()

    def change_wake(self, enabled):
        if self.save_preference("wake_enabled", enabled):
            self.options.message("")
            self.listener_retry_at = 0
            self.listener_problem = ""
        else:
            self.options.wake.setChecked(not enabled)
        self.sync_listener()
        self.refresh()

    def change_phrase(self, key):
        field = self.options.command_fields[key]
        phrase = " ".join(field.text().split())
        if not valid_phrase(phrase):
            self.options.message("Введите от одного до шести слов.")
        elif phrase != self.settings[key] and self.save_preference(key, phrase):
            self.options.message("")
            if key == "wake_phrase":
                self.stop_listener()
                self.sync_listener()
                self.refresh()
        field.setText(self.settings[key])

    def toggle_command_test(self):
        if self.command_test:
            self.cancel_command_test()
            return
        if self.state != "idle":
            return
        self.options.message("")
        self.stop_listener()
        self.command_test = "start"
        self.prepare_test_stage(f"Произнесите «{self.settings['wake_phrase']}».")
        self.sync_listener()
        self.refresh()

    def prepare_test_stage(self, message):
        self.test_peak = 0.0
        self.options.test_meter.setValue(0)
        self.options.show_test_heard("")
        self.options.show_test_status(message)
        self.test_timeout.start(20000)

    def command_test_expired(self):
        key = "wake_phrase" if self.command_test == "start" else "stop_phrase"
        if self.test_peak < .05:
            message = "Почти нет сигнала. Проверьте выбранный микрофон и громкость входа в Windows."
        else:
            message = f"Команда «{self.settings[key]}» не распознана за 20 секунд."
        self.finish_command_test(message)

    def cancel_command_test(self):
        if self.command_test:
            self.finish_command_test("Проверка отменена.")

    def finish_command_test(self, message, *, state="idle"):
        self.command_test = None
        self.test_timeout.stop()
        if self.listener:
            self.stop_listener()
        elif self.microphone:
            self.cancel_recording()
        self.options.show_test_status(message)
        self.set_state(state, message if state == "unavailable" else "")

    def stop_listener(self):
        if self.listener:
            self.listener.close()
            self.listener = None
            self.session += 1

    def listener_error(self, error):
        if self.command_test:
            self.finish_command_test(f"Не удалось проверить команды. {error}")
            return
        self.stop_listener()
        first_error = not self.listener_problem
        self.listener_problem = f"Микрофон недоступен. Повторяю подключение. {error}"
        self.listener_retry_at = time.monotonic() + 5
        if first_error:
            self.tray.showMessage(TITLE, self.listener_problem, QSystemTrayIcon.Warning)
        self.refresh()

    def sync_listener(self):
        should_listen = self.command_test == "start" or (
            self.settings["enabled"] and self.settings["wake_enabled"]
        )
        if self.state != "idle" or not should_listen or self.selecting_audio:
            self.stop_listener()
        elif self.listener is None and (self.command_test or time.monotonic() >= self.listener_retry_at):
            self.session += 1
            try:
                self.listener = WakeListener(self.engine, self.session, self.settings["wake_phrase"])
                self.listener_problem = ""
                self.listener_retry_at = 0
            except OSError as error:
                self.listener_error(error)

    def refresh(self):
        recording = self.state == "recording"
        active = self.settings["enabled"]
        label = "Отключить диктовку" if active else "Включить диктовку"
        self.toggle_action.setText(label)
        shortcut = hotkey_label(self.settings["hotkey"])
        tooltip = f"Голосовой ввод · {shortcut}" if active else "Диктовка отключена"
        if self.listener:
            tooltip += f"\nОжидаю команду «{self.settings['wake_phrase']}»"
        elif self.settings["wake_enabled"] and active and self.listener_problem:
            tooltip += f"\n{self.listener_problem}"
        elif active and not self.settings["wake_enabled"]:
            tooltip += "\nГолосовая активация выключена"
        self.tray.setToolTip(tooltip)
        self.wake_action.setChecked(self.settings["wake_enabled"])
        self.wake_action.setEnabled(active)
        self.options.wake.setEnabled(active)
        self.options.wake_status.setText(
            "Микрофон включён. Идёт проверка." if self.command_test else
            "Микрофон включён. Ожидаю команду." if self.listener else
            self.listener_problem if active and self.settings["wake_enabled"] and self.listener_problem else
            "Ожидание команды приостановлено." if self.settings["wake_enabled"] else
            "Голосовая активация выключена. Включите её для запуска диктовки голосом."
        )
        self.options.test_button.setText("Отменить проверку" if self.command_test else "Проверить команды")
        self.options.test_button.setEnabled(bool(self.command_test) or self.state == "idle")
        self.options.test_meter.setVisible(bool(self.command_test))
        for field in self.options.command_fields.values():
            field.setEnabled(not self.command_test)
        hint = f"Записать в приложение · {shortcut}" if active else "Включить диктовку в настройках"
        self.main.mic.set_icon("stop" if recording else "mic", "Завершить" if recording else hint)
        can_open = self.state in ("idle", "recording") and not self.command_test and not self.selecting_audio
        self.main.mic.setEnabled(can_open)
        self.panel.attachment.setEnabled(can_open)
        self.open_audio_action.setEnabled(can_open)
        self.update_panel()

    def update_panel(self):
        note = self.note
        if self.state == "recording" and not self.command_test:
            note = f"Завершить голосом: «{self.recording_stop_phrase}»."
        self.panel.display(self.preview, self.state, note, self.target is None)

    def set_state(self, state, note=""):
        self.state = state
        self.note = note
        self.sync_listener()
        self.refresh()

    def toggle_local(self):
        if self.state == "recording":
            self.stop_recording()
        elif not self.settings["enabled"]:
            self.show_settings()
        else:
            point = self.main.mapToGlobal(QPoint(0, self.main.height()-12))
            screen = self.main.screen()
            origin = screen.geometry().topLeft()
            physical = origin + (point-origin)*screen.devicePixelRatio()
            self.start_recording(None, (physical.x(), physical.y()))

    def panel_action(self):
        if self.state == "recording":
            self.stop_recording()
        elif self.state == "idle" and self.preview:
            self.copy_text()

    def start_recording(self, target, position, *, by_voice=False):
        self.options.example.hide()
        if self.state != "idle":
            self.panel.present(position)
            return
        self.preview = ""
        self.panel.elapsed = 0
        self.panel.levels = [0]*11
        if not self.settings["enabled"] and not self.command_test:
            self.set_state("idle", "Диктовка отключена. Нажмите «…», чтобы включить.")
            self.panel.present(position)
            return
        try:
            if self.listener:
                self.microphone = self.listener.mic
                self.listener = None
                if not by_voice:
                    self.microphone.pcm.clear()
            else:
                self.microphone = Microphone()
        except OSError as error:
            self.set_state("idle", f"Микрофон недоступен. {error}")
            self.panel.present(position)
            return
        self.target = target if target and target[2] != os.getpid() else None
        self.started = time.monotonic()
        self.session += 1
        self.sent_bytes = 0
        self.meter_bytes = 0
        self.stop_words = phrase_words(self.settings["stop_phrase"])
        self.recording_stop_phrase = self.settings["stop_phrase"]
        self.before_stop = None
        self.engine.send("start", self.session)
        self.set_state("recording")
        if not self.command_test:
            self.panel.present(position)

    def dismiss(self):
        if self.audio_job:
            self.audio_job.cancel()
            self.audio_job = None
            self.set_state("idle")
        if self.state == "recording":
            self.cancel_recording()
            self.set_state("idle")
        if self.state == "working":
            self.target = None
        self.panel.hide()

    def cancel_recording(self):
        if self.microphone:
            try:
                self.microphone.stop()
            except OSError:
                pass
            self.microphone = None
        if self.engine:
            self.engine.send("cancel", self.session)
        self.session += 1
        self.target = None
        self.preview = ""

    def stop_recording(self, *, insert=True, before_stop=None):
        if self.command_test:
            self.cancel_command_test()
            return
        if not self.microphone:
            return
        microphone, self.microphone = self.microphone, None
        try:
            pcm = microphone.stop()
        except OSError as error:
            self.cancel_recording()
            self.set_state("idle", f"Ошибка микрофона. {error}")
            return
        if len(pcm) < SAMPLE_RATE * 2 // 5:
            self.cancel_recording()
            self.set_state("idle", "Запись слишком короткая.")
            self.panel.dismiss.start(3000)
            return
        if not insert:
            self.target = None
        self.before_stop = before_stop
        self.set_state("working", "Завершение распознавания…")
        # A spoken stop already went through the streaming recognizer. Anything
        # captured after its detection does not belong to this dictation.
        self.engine.send("finish", self.session, pcm[self.sent_bytes:] if before_stop is None else b"")

    def _finish_result(self, text):
        if self.before_stop is not None:
            prefix = before_command(text, self.stop_words)
            text = self.before_stop if prefix is None else prefix
        self.finish_text(text)

    def finish_text(self, text, *, from_file=False, skipped_audio=False):
        self.preview = text
        if not text:
            self.set_state("idle", "Речь не обнаружена.")
            self.panel.dismiss.start(3000)
            return
        self.last_text = text
        self.options.result.setPlainText(text)
        self.options.copy.setEnabled(True)
        try:
            save_transcript(self.settings["history"], text)
            warning = ""
        except OSError:
            warning = " История не сохранена."
        if from_file:
            status = "Аудиофайл распознан. Кнопка копирует весь текст."
            if skipped_audio:
                status += " Нечитаемые фрагменты пропущены."
            self.set_state("idle", status + warning)
        elif self.target is None:
            self.set_state("idle", "Текст готов." + warning)
            self.panel.dismiss.start(7000)
        else:
            self._insert_after_release(time.monotonic() + 1.5, warning)

    def _insert_after_release(self, deadline, warning):
        released = keys_released(self.settings["hotkey"][1])
        if self.target is not None and not released and time.monotonic() < deadline:
            QTimer.singleShot(25, lambda: self._insert_after_release(deadline, warning))
            return
        inserted = self.target is not None and released and insert_text(self.last_text, self.target)
        status = "Текст вставлен." if inserted else "Текст готов. Нажмите значок копирования."
        self.set_state("idle", status + warning)
        self.panel.dismiss.start(1700 if inserted and not warning else 7000)

    def copy_text(self):
        QApplication.clipboard().setText(self.last_text)
        if self.state == "idle":
            self.set_state("idle", "Текст скопирован.")
        self.options.copy.setText("Скопировано")
        QTimer.singleShot(1500, lambda: self.options.copy.setText("Копировать"))

    def tick(self):
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "ready":
                self.set_state("idle")
            elif kind == "toggle":
                source, target, position = value
                if source is not self.hotkey:
                    continue
                if self.selecting_audio:
                    continue
                if self.command_test:
                    self.cancel_command_test()
                    continue
                if self.options.key.capturing:
                    self.options.key.end()
                elif self.state == "recording":
                    self.stop_recording()
                else:
                    self.start_recording(target, position)
            elif kind == "fatal":
                if self.command_test:
                    self.finish_command_test(f"TinyASR недоступен. {value}", state="unavailable")
                    continue
                self.cancel_recording()
                self.set_state("unavailable", f"TinyASR недоступен. {value}")
            elif kind in ("audio_progress", "audio_error", "audio_done"):
                self.handle_audio_event(kind, value)
            elif kind in ("heard", "error") and self.listener and value["id"] == self.listener.session:
                if kind == "error":
                    self.listener_error(value["text"])
                    continue
                if self.command_test:
                    self.options.show_test_heard(" ".join(word["text"] for word in value["words"]))
                if self.listener.matched(value["words"]):
                    if self.command_test == "start":
                        self.command_test = "stop"
                        self.prepare_test_stage(
                            f"Запуск распознан. Теперь произнесите «{self.settings['stop_phrase']}»."
                        )
                        self.start_recording(None, None, by_voice=True)
                    else:
                        self.start_recording(input_target(), caret_position(), by_voice=True)
            elif kind in ("preview", "result", "error") and value.get("id") == self.session:
                if kind == "preview" and self.state == "recording":
                    if self.command_test:
                        self.options.show_test_heard(value["text"])
                    prefix = before_command(value["text"], self.stop_words)
                    if prefix is not None:
                        if self.command_test:
                            self.finish_command_test("Обе команды распознаны.")
                        else:
                            self.preview = prefix
                            self.stop_recording(before_stop=prefix)
                    elif not self.command_test:
                        self.preview = value["text"]
                        self.update_panel()
                elif kind == "result":
                    self._finish_result(value["text"])
                elif kind == "error":
                    if self.command_test:
                        self.finish_command_test(f"Ошибка распознавания. {value['text']}")
                    else:
                        self.cancel_recording()
                        self.set_state("idle", f"Ошибка распознавания. {value['text']}")
        if self.listener:
            try:
                self.listener.poll()
                if self.command_test:
                    self.update_test_meter(self.listener.mic.pcm)
            except OSError as error:
                self.listener_error(error)
        elif self.microphone:
            try:
                self._poll_microphone()
            except OSError as error:
                if self.command_test:
                    self.finish_command_test(f"Ошибка микрофона. {error}")
                else:
                    self.cancel_recording()
                    self.set_state("idle", f"Ошибка микрофона. {error}")
        elif self.state == "idle" and self.listener_retry_at and time.monotonic() >= self.listener_retry_at:
            self.listener_retry_at = 0
            self.sync_listener()
            self.refresh()
        if self.settings["theme"] == "system" and time.monotonic() - self.theme_checked > 2:
            self.apply_theme()

    def _poll_microphone(self):
        elapsed = int(time.monotonic() - self.started)
        if self.microphone.poll() or elapsed >= MAX_SECONDS:
            self.stop_recording()
            return
        captured = len(self.microphone.pcm)
        if captured - self.sent_bytes >= CHUNK_BYTES:
            self.engine.send("push", self.session, bytes(self.microphone.pcm[self.sent_bytes:captured]))
            self.sent_bytes = captured
        if captured != self.meter_bytes:
            self.panel.elapsed = elapsed
            self.panel.level(self.microphone.pcm)
            if self.command_test:
                self.update_test_meter(self.microphone.pcm)
            self.meter_bytes = captured

    def update_test_meter(self, pcm):
        level = audio_level(pcm)
        self.test_peak = max(level, self.test_peak)
        self.options.test_meter.setValue(round(level * 100))

    def close(self):
        self.timer.stop()
        if self.audio_job:
            self.audio_job.cancel()
        self.test_timeout.stop()
        self.command_test = None
        self.stop_listener()
        self.hotkey.close()
        self.tray.hide()
        if self.microphone:
            try:
                self.microphone.stop()
            except OSError:
                pass
        if self.engine:
            self.engine.close()


def transcribe_wav(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, SAMPLE_RATE):
            raise ValueError("Ожидается WAV PCM 16 бит, 16 кГц, моно.")
        if wav.getnframes() > MAX_SECONDS * SAMPLE_RATE:
            raise ValueError("Максимальная длительность WAV — 2 минуты.")
        pcm = wav.readframes(wav.getnframes())
    with start_worker() as worker:
        try:
            ready = json.loads(worker.stdout.readline())
            if ready["type"] != "ready":
                raise RuntimeError(ready.get("text", "Ошибка загрузки TinyASR."))
            send_pcm(worker, pcm)
            reply = json.loads(worker.stdout.readline())
            if reply["type"] != "result":
                raise RuntimeError(reply.get("text", "Ошибка распознавания."))
            return reply["text"]
        finally:
            worker.stdin.close()


def main():
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("--wav", type=Path, help="распознать WAV и вывести текст")
    parser.add_argument("--tray", action="store_true", help="запуститься в трее")
    args = parser.parse_args()
    if args.wav:
        try:
            print(transcribe_wav(args.wav))
        except (OSError, ValueError, RuntimeError, wave.Error) as error:
            sys.exit(str(error))
        return
    import ctypes

    handle = lock_instance()
    if handle is None:
        if not args.tray:
            ctypes.windll.user32.MessageBoxW(None, "Приложение уже запущено. Откройте его значок в трее.", TITLE, 0x40)
        return
    try:
        application = QApplication(sys.argv[:1])
        application.setQuitOnLastWindowClosed(False)
        application.setWindowIcon(QIcon(str(ROOT / "assets" / "app.ico")))
        application.setFont(font(14))
        dictation = Dictation(start_hidden=args.tray)
        application.aboutToQuit.connect(dictation.close)
        application.exec()
    except Exception as error:
        ctypes.windll.user32.MessageBoxW(None, str(error), TITLE, 0x10)
        raise
    finally:
        close_handle(handle)


if __name__ == "__main__":
    main()
