"""Neon desktop surfaces and settings. Geometry is in Qt logical pixels."""

from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath,
    QPen, QTextLayout, QTextOption,
)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QHBoxLayout, QLabel,
    QComboBox, QDialog, QFileDialog, QLineEdit, QProgressBar, QPushButton, QSlider, QStackedWidget,
    QSystemTrayIcon, QTextEdit, QVBoxLayout, QWidget,
)

from localization import APP_NAME, LANGUAGES, tr
from preferences import DEFAULT_HOTKEY, PANEL_RANGES, THEMES, hotkey_label, valid_hotkey
from speech_models import BASE_MODEL, BY_LANGUAGE, installed, language_label, ordered_languages
from windows_io import audio_level, place_panel


DARK = dict(sheet="#212129", paper="#1c1b27", ink="#f4f3fc", muted="#b6b4c7",
            line="#3c3b49", soft="#30303b", violet="#b1a0ff", pink="#f080c1",
            contrast="#201737", text="#cfc4ff", shadow="#050414")
LIGHT = dict(sheet="#ffffff", paper="#faf9ff", ink="#1d1b2c", muted="#666377",
             line="#e4e1ed", soft="#f0eef6", violet="#6641ce", pink="#ce468d",
             contrast="#ffffff", text="#503597", shadow="#241039")


def font(size, bold=False):
    face = QFont("Segoe UI")
    face.setPixelSize(size)
    face.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return face


def fade(color, alpha):
    tint = QColor(color)
    tint.setAlpha(alpha)
    return tint


def gradient(rect, start, end):
    fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
    fill.setColorAt(0, QColor(start))
    fill.setColorAt(1, QColor(end))
    return fill


def plate(painter, rect, colors, radius, neon=False):
    painter.setPen(Qt.NoPen)
    if neon:
        glow = gradient(rect, colors["violet"], colors["pink"])
        for spread in range(14, 0, -1):
            painter.setOpacity(.073 * (1 - spread / 15))
            painter.setBrush(glow)
            painter.drawRoundedRect(rect.adjusted(-spread, -spread, spread, spread),
                                    radius + spread, radius + spread)
        painter.setOpacity(1)
        painter.setBrush(glow)
        painter.drawRoundedRect(rect, radius, radius)
        rect = rect.adjusted(1.6, 1.6, -1.6, -1.6)
        radius -= 1.6
        painter.setBrush(gradient(rect, colors["paper"], colors["sheet"]))
    else:
        for i in range(10, 0, -1):
            painter.setBrush(fade(colors["shadow"], 2 + (10 - i)))
            painter.drawRoundedRect(rect.adjusted(-i, 3-i, i, 3+i), radius+i, radius+i)
        painter.setBrush(QColor(colors["sheet"]))
        painter.setPen(QPen(QColor(colors["line"]), 1))
    painter.drawRoundedRect(rect, radius, radius)


def glyph(p, name, color, x, y, size):
    p.save()
    p.translate(x, y)
    p.scale(size / 24, size / 24)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(color), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if name == "mic":
        p.drawRoundedRect(QRectF(8.7, 2, 6.6, 12.5), 3.3, 3.3)
        p.drawArc(QRectF(5.2, 4.8, 13.6, 13.6), 180*16, 180*16)
        p.drawLine(12, 19, 12, 22)
    elif name == "more":
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        for cx in (5, 12, 19):
            p.drawEllipse(QPointF(cx, 12), 1.85, 1.85)
    elif name == "close":
        p.drawLine(6, 6, 18, 18)
        p.drawLine(6, 18, 18, 6)
    elif name == "stop":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(5, 5, 14, 14), 3, 3)
    elif name == "send":
        path = QPainterPath(QPointF(2, 10))
        for point in [(22, 2), (14, 22), (10, 14), (2, 10)]:
            path.lineTo(*point)
        path.moveTo(10, 14)
        path.lineTo(22, 2)
        p.drawPath(path)
    elif name == "tray":
        p.drawLine(5, 13, 19, 13)
    elif name == "copy":
        p.drawRoundedRect(QRectF(8, 8, 13, 13), 3, 3)
        p.drawPolyline([QPointF(4, 16), QPointF(3, 15), QPointF(3, 4),
                        QPointF(4, 3), QPointF(15, 3), QPointF(16, 4)])
    elif name == "clip":
        path = QPainterPath(QPointF(9, 15))
        path.lineTo(16.2, 7.8)
        path.cubicTo(18.9, 5.1, 21.7, 8, 19.2, 10.4)
        path.lineTo(11.9, 17.8)
        path.cubicTo(7.7, 22, 2.4, 17.2, 6.7, 12.9)
        path.lineTo(14.2, 5.3)
        p.drawPath(path)
    p.restore()


class Circle(QPushButton):
    def __init__(self, parent, icon, label, action, size=36, style="plain"):
        super().__init__(parent)
        self.style = style
        self.set_icon(icon, label)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(size, size)
        self.clicked.connect(lambda: action())

    def set_icon(self, icon, label):
        self.symbol = icon
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.update()

    def paintEvent(self, event):
        c = self.window().colors
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(Qt.NoPen)
        ink = c["ink"]
        if self.style == "primary":
            p.setBrush(gradient(r, c["violet"], c["pink"]))
            ink = c["contrast"]
        elif self.style == "action":
            p.setBrush(fade(c["violet"], 45))
            ink = c["violet"]
        elif self.style == "island":
            p.setBrush(QColor(c["sheet"]))
            p.setPen(QPen(QColor(c["line"]), 1))
        p.drawEllipse(r)
        if self.underMouse() or self.isDown() or self.hasFocus():
            p.setPen(Qt.NoPen)
            p.setBrush(fade(c["violet"], 65 if self.isDown() else 32))
            p.drawEllipse(r)
        size = 23 if self.style == "primary" or self.symbol == "more" else 19
        offset = (self.width()-size)/2
        glyph(p, self.symbol, ink, offset, offset, size)


class Surface(QWidget):
    colors = LIGHT

    def __init__(self, title, flags=Qt.Window):
        super().__init__(None, flags | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(title)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.windowHandle().startSystemMove()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        plate(p, QRectF(self.rect()).adjusted(13, 13, -13, -13), self.colors, 23)

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()


class Launcher(Surface):
    def __init__(self, app):
        super().__init__(APP_NAME)
        self.setFixedSize(362, 96)
        self.mic = Circle(self, "mic", tr("Записать в приложение"), app.toggle_local, 46, "primary")
        self.mic.move(27, 25)
        self.more = Circle(self, "more", tr("Настройки"), app.show_settings)
        self.more.move(299, 30)
        self.to_tray = Circle(self, "tray", tr("Свернуть в трей"), app.minimize)
        self.to_tray.move(261, 30)
        self.to_tray.hide()

    def enterEvent(self, event):
        self.to_tray.show()

    def leaveEvent(self, event):
        self.to_tray.hide()

    def changeEvent(self, event):
        if self.isMinimized() and self.isVisible() and QSystemTrayIcon.isSystemTrayAvailable():
            QTimer.singleShot(0, self.hide)
        super().changeEvent(event)

    def closeEvent(self, event):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            QApplication.quit()
        super().closeEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(font(17, True))
        p.setPen(QColor(self.colors["ink"]))
        p.drawText(89, 54, APP_NAME)


class Overlay(Surface):
    moved = Signal(list)

    def __init__(self, app, example=False):
        super().__init__(tr("Диктовка"), Qt.Tool | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.example = example
        self.cancel = Circle(self, "close", tr("Закрыть"), self.hide if example else app.dismiss, 38, "island")
        self.more = Circle(self, "more", tr("Настройки"), app.show_settings, 38, "island")
        self.action = Circle(self, "send", tr("Завершить и вставить"), app.panel_action, 40, "action")
        self.attachment = Circle(self, "clip", tr("Распознать аудиофайл"), app.choose_audio_file, 38, "island")
        self.more.setHidden(example)
        self.setCursor(Qt.OpenHandCursor)
        self.drag_origin = None
        self.dragged = False
        self.dismiss = QTimer(self, singleShot=True)
        self.dismiss.timeout.connect(self.hide)
        self.position = None
        self.levels = [0] * 11
        self.elapsed = 0
        self.content = ("", "idle", "", True)
        self.configure(app.settings)

    def configure(self, settings):
        self.pinned = settings["panel_position"]
        self.text_size = settings["font_size"]
        self.scale = settings["panel_size"] / 100
        self.saved_opacity = 1 - settings["transparency"] / 100
        self.setWindowOpacity(1.0 if self.isVisible() and self.underMouse() else self.saved_opacity)
        width = round(468 * self.scale)
        self.setFixedWidth(width)
        self.cancel.move(width - (55 if self.example else 100), 12)
        self.more.move(width - 55, 12)
        self.attachment.move(width - 145, 12)
        self.action.move(width - 72, 76)
        self.display(*self.content)
        if self.isVisible():
            self.reposition()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_origin = event.globalPosition().toPoint() - self.pos()
            self.dragged = False
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag_origin is not None:
            point = event.globalPosition().toPoint() - self.drag_origin
            if self.dragged or (point - self.pos()).manhattanLength() >= 4:
                self.dragged = True
                self.move_inside(point)

    def mouseReleaseEvent(self, event):
        if self.drag_origin is not None and event.button() == Qt.LeftButton:
            self.drag_origin = None
            self.setCursor(Qt.OpenHandCursor)
            if self.dragged:
                self.pinned = [self.x(), self.y()]
                self.moved.emit(self.pinned)

    def hideEvent(self, event):
        self.drag_origin = None
        self.setCursor(Qt.OpenHandCursor)
        self.setWindowOpacity(self.saved_opacity)
        super().hideEvent(event)

    def enterEvent(self, event):
        self.setWindowOpacity(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setWindowOpacity(self.saved_opacity)
        super().leaveEvent(event)

    def move_inside(self, point):
        screen = QApplication.screenAt(point + self.rect().center()) or QApplication.screenAt(point)
        area = (screen or QApplication.primaryScreen()).availableGeometry()
        self.move(max(area.left(), min(point.x(), area.right()+1-self.width())),
                  max(area.top(), min(point.y(), area.bottom()+1-self.height())))

    def present(self, position):
        self.dismiss.stop()
        self.position = position
        self.reposition()
        self.show()
        self.reposition()

    def reposition(self):
        if self.drag_origin is not None:
            return
        if self.pinned is not None:
            self.move_inside(QPoint(*self.pinned))
        elif self.example:
            self.move_inside(self.position)
        elif self.position is not None:
            scale = self.devicePixelRatioF()
            place_panel(int(self.winId()), self.position, round(self.width()*scale), round(self.height()*scale))

    def level(self, pcm):
        self.levels = self.levels[1:] + [audio_level(pcm)]
        self.update()

    def display(self, text, state, note, local):
        self.content = text, state, note, local
        self.listening = state == "recording"
        self.note = note if text or self.listening else ""
        self.action.setVisible(not self.example and (self.listening or (state == "idle" and bool(text))))
        self.attachment.setVisible(not self.example and state in ("idle", "recording"))
        cancel_label = (tr("Отменить обработку файла") if state == "file" else
                        tr("Отменить диктовку") if self.listening else tr("Закрыть"))
        self.cancel.set_icon("close", cancel_label)
        if self.listening:
            self.action.set_icon("send", tr("Завершить") if local else tr("Завершить и вставить"))
        else:
            self.action.set_icon("copy", tr("Копировать текст"))
        self.face = font(self.text_size)
        metrics = QFontMetrics(self.face)
        self.spacing = max(metrics.height(), round(self.text_size * 1.5))
        self.baseline = 77 + metrics.ascent()
        body = text or (tr("Слушаю…") if self.listening else note)
        self.lines = self.wrap(body, self.face, self.width()-126)[-4:]
        self.note_lines = self.wrap(self.note, font(13), self.width()-74)
        height = 77 + max(round(92*self.scale), 38 + self.spacing * max(1, len(self.lines)))
        self.footer_baseline = height - 10
        if self.note_lines:
            height += 26 + 17 * (len(self.note_lines)-1)
        if height != self.height():
            self.setFixedHeight(height)
            if self.isVisible():
                self.reposition()
        self.update()

    @staticmethod
    def wrap(text, face, width):
        layout = QTextLayout(text, face)
        wrap = QTextOption()
        wrap.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(wrap)
        layout.beginLayout()
        lines = []
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            lines.append(text[line.textStart():line.textStart()+line.textLength()].rstrip())
        layout.endLayout()
        return lines

    def paintEvent(self, event):
        c = self.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        plate(p, QRectF(18, 13, 113, 36), c, 18)
        p.setPen(QPen(QColor(c["violet"]), 2.5, Qt.SolidLine, Qt.RoundCap))
        for i, level in enumerate(self.levels):
            size = 1 + level * 9
            p.drawLine(QPointF(32+i*4.4, 31-size), QPointF(32+i*4.4, 31+size))
        p.setPen(QColor(c["muted"]))
        p.setFont(font(13))
        p.drawText(88, 36, f"{self.elapsed//60:02d}:{self.elapsed%60:02d}")
        plate(p, QRectF(16, 61, self.width()-32, self.height()-77), c, 23, True)
        p.setPen(QColor(c["text"]))
        p.setFont(self.face)
        for i, line in enumerate(self.lines):
            p.drawText(37, self.baseline+i*self.spacing, line)
        if self.listening and self.lines:
            x = 40 + p.fontMetrics().horizontalAdvance(self.lines[-1])
            y = self.baseline + (len(self.lines)-1)*self.spacing
            p.setPen(QPen(QColor(c["violet"]), 2))
            p.drawLine(x, y-self.text_size+3, x, y+3)
        if self.note_lines:
            p.setFont(font(13))
            p.setPen(QColor(c["muted"]))
            for index, line in enumerate(self.note_lines):
                p.drawText(37, self.footer_baseline + index*17, line)


class ShortcutButton(QPushButton):
    chosen = Signal(tuple)
    hint = Signal(str)

    def __init__(self):
        super().__init__()
        self.capturing = False
        self.clicked.connect(self.begin)

    def begin(self):
        self.capturing = True
        self.setText(tr("Нажмите клавиши…"))
        self.setFocus()
        self.hint.emit(tr("Ctrl, Alt или Shift + буква, цифра, пробел или F1–F11. Esc — отмена."))

    def end(self):
        self.capturing = False
        self.setText(hotkey_label(self.shortcut))
        self.hint.emit("")

    def focusOutEvent(self, event):
        if self.capturing:
            self.end()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if not self.capturing:
            return super().keyPressEvent(event)
        if event.key() == Qt.Key_Escape:
            self.end()
            return
        if event.isAutoRepeat() or event.key() in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            return
        mods = event.modifiers()
        mask = sum(bit for flag, bit in ((Qt.ControlModifier, 2), (Qt.AltModifier, 1),
                                         (Qt.ShiftModifier, 4)) if mods & flag)
        candidate = mask, event.nativeVirtualKey()
        if not valid_hotkey(candidate) or mods & Qt.MetaModifier:
            self.hint.emit(tr("Добавьте Ctrl, Alt или Shift к букве, цифре, пробелу или F1–F11."))
            return
        self.end()
        self.chosen.emit(candidate)


class Switch(QCheckBox):
    def __init__(self, caption, parent):
        super().__init__(caption, parent)
        self.setFixedHeight(34)
        self.setCursor(Qt.PointingHandCursor)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.window().colors
        p.setFont(font(14))
        p.setPen(QColor(c["ink"]))
        p.drawText(0, 22, self.text())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["violet"] if self.isChecked() else c["muted"]))
        p.drawRoundedRect(QRectF(self.width()-42, 6, 40, 22), 11, 11)
        p.setBrush(QColor(c["sheet"]))
        p.drawEllipse(QPointF(self.width() - (13 if self.isChecked() else 31), 17), 8, 8)
        if self.hasFocus():
            p.setPen(QPen(QColor(c["violet"]), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.width()-44, 4, 43, 26), 13, 13)


class ModelDialog(QDialog):
    def __init__(self, app, parent):
        super().__init__(parent)
        self.app = app
        self.transferring = False
        self.setObjectName("speechModels")
        self.setWindowTitle(tr("Языки диктовки"))
        self.setMinimumWidth(410)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(10)
        layout.addWidget(QLabel(tr("Выберите язык для загрузки")))
        self.languages = QComboBox()
        self.languages.setAccessibleName(tr("Языки диктовки"))
        for code in ordered_languages():
            if BY_LANGUAGE[code] != BASE_MODEL:
                self.languages.addItem(language_label(code), code)
        self.languages.currentIndexChanged.connect(self.update_selection)
        layout.addWidget(self.languages)
        self.note = QLabel()
        self.note.setObjectName("path")
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.progress = QProgressBar()
        self.progress.setAccessibleName(tr("Загрузка модели…"))
        self.progress.hide()
        layout.addWidget(self.progress)
        actions = QHBoxLayout()
        self.download = QPushButton(tr("Скачать"))
        self.download.clicked.connect(lambda: app.get_model(self.languages.currentData()))
        self.import_file = QPushButton(tr("Открыть файл модели…"))
        self.import_file.clicked.connect(self.choose_file)
        close = QPushButton(tr("Закрыть"))
        close.clicked.connect(self.close)
        actions.addWidget(self.download)
        actions.addWidget(self.import_file)
        actions.addStretch()
        actions.addWidget(close)
        layout.addLayout(actions)
        self.update_selection()

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Открыть файл модели…"), "", tr("Модель TinyASR (*.tzf.gz)"))
        if path:
            self.app.get_model(self.languages.currentData(), Path(path))

    def update_selection(self):
        language = self.languages.currentData()
        ready = installed(language)
        self.download.setEnabled(not self.transferring and not ready)
        self.import_file.setEnabled(not self.transferring and not ready)
        if not self.transferring:
            self.note.setText(
                tr("Установлен. Выберите его в списке «Язык распознавания».") if ready else
                tr("Размер загрузки — {size:.1f} МБ. После установки язык работает офлайн.",
                   size=BY_LANGUAGE[language].size / 1_000_000)
            )

    def start_transfer(self):
        self.transferring = True
        self.languages.setEnabled(False)
        self.progress.setValue(0)
        self.progress.show()
        self.note.setText(tr("Устанавливаю модель…"))
        self.update_selection()

    def finish_transfer(self, error):
        self.transferring = False
        self.languages.setEnabled(True)
        self.progress.hide()
        self.update_selection()
        if error:
            self.note.setText(tr("Не удалось установить модель. {error}", error=error))


class Settings(Surface):
    command_test_closed = Signal()

    def __init__(self, app):
        super().__init__(tr("Настройки голосового ввода"), Qt.Tool)
        self.app = app
        self.setFixedWidth(448)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(37, 29, 37, 32)
        layout.setSpacing(9)

        def row():
            group = QHBoxLayout()
            group.setSpacing(6)
            layout.addLayout(group)
            return group

        def button(label, slot):
            control = QPushButton(label)
            control.setCursor(Qt.PointingHandCursor)
            control.clicked.connect(lambda: slot())
            return control

        title = row()
        heading = QLabel(tr("Настройки"))
        heading.setFont(font(21, True))
        title.addWidget(heading, 1)
        title.addWidget(Circle(self, "close", tr("Закрыть"), self.hide))
        tabs = row()
        self.pages = QStackedWidget()
        self.tabs = QButtonGroup(self)
        for index, name in enumerate((tr("Основные"), tr("Панель и голос"))):
            tab = button(name, lambda index=index: self.pages.setCurrentIndex(index))
            tab.setCheckable(True)
            tab.setChecked(index == 0)
            self.tabs.addButton(tab)
            tabs.addWidget(tab, 1)
            self.pages.addWidget(QWidget())
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        self.hint.hide()
        layout.addWidget(self.hint)
        layout.addWidget(self.pages)
        outer = layout
        layout = QVBoxLayout(self.pages.widget(0))
        layout.setContentsMargins(0, 3, 0, 3)
        layout.setSpacing(9)
        self.ui_language = self.language_picker(row(), tr("Язык интерфейса"), app.settings["ui_language"])
        self.ui_language.activated.connect(lambda _: app.change_interface_language(self.ui_language.currentData()))
        layout.addWidget(QLabel(tr("Оформление")))
        themes = row()
        self.group = QButtonGroup(self)
        for key, name in THEMES.items():
            choice = button(tr(name), lambda key=key: app.change_theme(key))
            choice.setCheckable(True)
            choice.setChecked(key == app.settings["theme"])
            self.group.addButton(choice)
            themes.addWidget(choice, 1)
        layout.addSpacing(2)
        keys = row()
        keys.addWidget(QLabel(tr("Диктовка")), 1)
        self.key = ShortcutButton()
        self.key.setToolTip(tr("Нажмите, чтобы изменить сочетание клавиш"))
        self.key.shortcut = app.settings["hotkey"]
        self.key.end()
        self.key.chosen.connect(app.change_shortcut)
        self.key.setCursor(Qt.PointingHandCursor)
        keys.addWidget(self.key)
        reset = button(tr("Сбросить"), lambda: app.change_shortcut(DEFAULT_HOTKEY))
        reset.setToolTip(tr("Вернуть Alt + Пробел"))
        keys.addWidget(reset)
        self.key.hint.connect(self.message)
        self.enabled = Switch(tr("Голосовой ввод"), self)
        self.enabled.setChecked(app.settings["enabled"])
        self.enabled.clicked.connect(app.change_enabled)
        layout.addWidget(self.enabled)
        self.startup = Switch(tr("Запускать с Windows в трее"), self)
        self.startup.clicked.connect(app.change_autostart)
        layout.addWidget(self.startup)
        self.history_enabled = Switch(tr("Сохранять историю"), self)
        self.history_enabled.setChecked(app.settings["history_enabled"])
        self.history_enabled.clicked.connect(app.change_history_enabled)
        layout.addWidget(self.history_enabled)
        history = row()
        history.addWidget(QLabel(tr("Папка истории")), 1)
        history.addWidget(button(tr("Выбрать…"), app.choose_folder))
        history.addWidget(button(tr("Открыть"), app.open_folder))
        self.folder = QLabel()
        self.folder.setObjectName("path")
        self.folder.setFixedWidth(370)
        self.set_folder(app.settings["history"])
        layout.addWidget(self.folder)
        result_row = row()
        result_row.addWidget(QLabel(tr("Последний текст")), 1)
        self.copy = button(tr("Копировать"), app.copy_text)
        self.copy.setEnabled(False)
        result_row.addWidget(self.copy)
        self.result = QTextEdit()
        self.result.setReadOnly(True)
        self.result.setPlaceholderText(tr("Здесь появится результат диктовки"))
        self.result.setFixedHeight(86)
        layout.addWidget(self.result)
        layout.addStretch()

        layout = QVBoxLayout(self.pages.widget(1))
        layout.setContentsMargins(0, 5, 0, 4)
        layout.setSpacing(10)
        self.example = Overlay(app, example=True)
        self.example.moved.connect(app.pin_panel)
        self.example.levels = [.2, .4, .3, .7, .9, .8, .4, .7, .5, .3, .1]
        self.example.display(tr("Так будет выглядеть текст во время диктовки."), "idle", "", True)
        self.pages.currentChanged.connect(self.change_page)
        self.command_test_closed.connect(app.cancel_command_test)
        heading = row()
        heading.addWidget(QLabel(tr("Всплывающая панель")), 1)
        heading.addWidget(button(tr("Предпросмотр"), self.show_example))
        self.sliders = {}
        for key, name, suffix in (("panel_size", tr("Размер панели"), "%"),
                                  ("transparency", tr("Прозрачность"), "%"),
                                  ("font_size", tr("Размер шрифта"), tr(" пкс"))):
            slider_row = row()
            title = QLabel(name)
            title.setFixedWidth(123)
            slider_row.addWidget(title)
            slider = QSlider(Qt.Horizontal)
            slider.setAccessibleName(name)
            slider.setRange(*PANEL_RANGES[key][:2])
            slider.setValue(app.settings[key])
            slider.setFixedHeight(26)
            self.sliders[key] = slider
            slider_row.addWidget(slider, 1)
            value = QLabel(f"{slider.value()}{suffix}")
            value.setFixedWidth(55)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            slider_row.addWidget(value)
            slider.valueChanged.connect(lambda n, label=value, unit=suffix: label.setText(f"{n}{unit}"))
            slider.valueChanged.connect(lambda n, key=key: app.panel_setting(key, n))
        placement = row()
        self.placement = QLabel()
        self.set_placement(app.settings["panel_position"])
        placement.addWidget(self.placement, 1)
        placement.addWidget(button(tr("Вернуть к курсору"), lambda: app.pin_panel(None)))
        drag_tip = QLabel(tr("Перетащите панель за текст, чтобы закрепить её на экране."))
        drag_tip.setObjectName("path")
        drag_tip.setWordWrap(True)
        layout.addWidget(drag_tip)
        layout.addSpacing(6)
        self.models = ModelDialog(app, self)
        language_row = row()
        self.speech_language = self.language_picker(language_row, tr("Язык распознавания"), app.settings["speech_language"],
                                                    languages={})
        self.speech_language.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.speech_language.setMinimumContentsLength(12)
        self.speech_language.setMaximumWidth(195)
        self.reload_speech_languages()
        language_row.addWidget(button(tr("Языки…"), self.models.open))
        self.speech_language.activated.connect(lambda _: app.change_speech_language(self.speech_language.currentData()))
        self.wake = Switch(tr("Голосовая активация"), self)
        self.wake.setChecked(app.settings["wake_enabled"])
        self.wake.clicked.connect(app.change_wake)
        layout.addWidget(self.wake)
        self.wake_status = QLabel()
        self.wake_status.setObjectName("path")
        self.wake_status.setWordWrap(True)
        layout.addWidget(self.wake_status)
        self.command_fields = {}
        for key, label in (("wake_phrase", tr("Фраза запуска")), ("stop_phrase", tr("Фраза завершения"))):
            command = row()
            caption = QLabel(label)
            caption.setFixedWidth(123)
            command.addWidget(caption)
            field = QLineEdit(app.commands[key])
            field.setMaxLength(64)
            field.setAccessibleName(label)
            field.setPlaceholderText(tr("Задайте фразу"))
            field.editingFinished.connect(lambda key=key: app.change_phrase(key))
            command.addWidget(field, 1)
            self.command_fields[key] = field
        self.test_button = button(tr("Проверить команды"), app.toggle_command_test)
        layout.addWidget(self.test_button, alignment=Qt.AlignLeft)
        self.test_status = QLabel()
        self.test_status.setObjectName("hint")
        self.test_status.setTextFormat(Qt.PlainText)
        self.test_status.setWordWrap(True)
        self.test_status.hide()
        layout.addWidget(self.test_status)
        self.test_meter = QProgressBar()
        self.test_meter.setRange(0, 100)
        self.test_meter.setTextVisible(False)
        self.test_meter.setAccessibleName(tr("Уровень микрофона при проверке команд"))
        self.test_meter.setFixedHeight(6)
        self.test_meter.hide()
        layout.addWidget(self.test_meter)
        self.test_heard = QLabel()
        self.test_heard.setObjectName("path")
        self.test_heard.setTextFormat(Qt.PlainText)
        self.test_heard.setWordWrap(True)
        self.test_heard.hide()
        layout.addWidget(self.test_heard)
        layout.addStretch()

        layout = outer
        layout.addSpacing(2)
        bottom = row()
        bottom.addWidget(button(tr("Свернуть в трей"), app.minimize))
        bottom.addStretch()
        bottom.addWidget(button(tr("Выйти"), QApplication.quit))

    def language_picker(self, layout, label, active, languages=LANGUAGES):
        layout.addWidget(QLabel(label), 1)
        picker = QComboBox()
        picker.setAccessibleName(label)
        for language, name in languages.items():
            picker.addItem(name, language)
        picker.setCurrentIndex(picker.findData(active))
        layout.addWidget(picker)
        return picker

    def reload_speech_languages(self):
        active = self.app.settings["speech_language"]
        self.speech_language.clear()
        for language in ordered_languages():
            if installed(language):
                self.speech_language.addItem(language_label(language), language)
        self.speech_language.setCurrentIndex(self.speech_language.findData(active))

    def set_placement(self, point):
        self.placement.setText(tr("У курсора") if point is None else tr("Позиция закреплена"))

    def show_example(self):
        area = self.screen().availableGeometry()
        left = self.x() - self.example.width()
        right = self.x() + self.width()
        x = right if area.right() - right > self.x() - area.left() else left
        self.example.present(QPoint(x, self.y() + 10))

    def hideEvent(self, event):
        self.example.hide()
        self.command_test_closed.emit()
        super().hideEvent(event)

    def change_page(self, index):
        if index == 0:
            self.example.hide()
            self.command_test_closed.emit()

    def show_test_status(self, text):
        self.test_status.setText(text)
        self.test_status.setVisible(bool(text))
        self.adjustSize()

    def show_test_heard(self, text):
        display = tr("Распознано: «{text}»", text=text[-110:]) if text else ""
        if self.test_heard.text() != display:
            self.test_heard.setText(display)
            self.test_heard.setVisible(bool(display))
            self.adjustSize()

    def message(self, text):
        self.hint.setText(text)
        self.hint.setVisible(bool(text))
        self.adjustSize()

    def set_folder(self, path):
        self.folder.setToolTip(path)
        self.folder.setText(QFontMetrics(font(13)).elidedText(path, Qt.ElideMiddle, 365))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    def apply_palette(self, colors):
        self.colors = colors
        self.example.colors = colors
        self.example.update()
        self.setStyleSheet("""
            QDialog#speechModels { background: %(sheet)s; }
            QLabel { color: %(ink)s; }
            QLabel#path { color: %(muted)s; font-size: 13px; }
            QLabel#hint { color: %(violet)s; font-size: 13px; }
            QPushButton { color: %(ink)s; background: %(soft)s; border-radius: 16px;
                          padding: 0 12px; min-height: 32px; font-size: 13px; }
            QPushButton:hover, QPushButton:focus { color: %(violet)s; }
            QPushButton:checked { background: %(violet)s; color: %(contrast)s; }
            QPushButton:disabled { color: %(muted)s; }
            QComboBox { color: %(ink)s; background: %(soft)s; border-radius: 16px;
                        padding: 0 25px 0 12px; min-height: 32px; }
            QComboBox QAbstractItemView { color: %(ink)s; background: %(sheet)s;
                                          selection-background-color: %(soft)s; }
            QSlider::groove:horizontal { height: 5px; background: %(soft)s; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: %(violet)s; border-radius: 2px; }
            QSlider::handle:horizontal { background: %(violet)s; width: 17px;
                                          margin: -6px 0; border-radius: 8px; }
            QProgressBar { background: %(soft)s; border-radius: 3px; }
            QProgressBar::chunk { background: %(violet)s; border-radius: 3px; }
            QLineEdit, QTextEdit { background: %(paper)s; color: %(ink)s; padding: 7px;
                        border: 1px solid %(line)s; border-radius: 13px; }
            QScrollBar:vertical { width: 7px; background: transparent; }
            QScrollBar::handle:vertical { background: %(muted)s; border-radius: 3px; min-height: 14px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """ % colors)
        self.adjustSize()
