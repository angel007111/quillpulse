# QuillPulse

**English** · [Русский](README.md)

[![Download QuillPulse for Windows](https://img.shields.io/github/v/release/angel007111/quillpulse?label=Windows%20Download&logo=github&style=for-the-badge)](https://github.com/angel007111/quillpulse/releases/latest)

QuillPulse is a free offline voice input app for Windows, based on TinyASR. Dictate into the active text field or transcribe a local audio file. English, Russian and Ukrainian speech are available out of the box. Download French, German, Spanish and other languages in Settings.

![QuillPulse dictation panel and French language download](https://raw.githubusercontent.com/angel007111/quillpulse/v1.2.0/docs/images/quillpulse-en.png)

## Download

The [latest release](https://github.com/angel007111/quillpulse/releases/latest) contains these options.

| File | How to start |
| --- | --- |
| `*-Windows-Portable.zip` | Extract the whole folder somewhere writable. Double-click `QuillPulse.exe`. |
| `*-Windows.msi` | Install for your Windows account. Open **QuillPulse** from the Start menu. |

Both packages select native dependencies for Windows x64 (Intel or AMD) or Windows ARM64. The first launch uses the internet to download the Windows runtime components. The base speech model and engine are included. After setup, dictation and file transcription run offline.

## Dictation

1. Place the caret in the text field where you want the result and press **Alt + Space** to begin.
2. Watch recognition update in the floating panel. Press **Alt + Space** again or select the arrow to finish and insert the result. Select **×** to cancel.
3. If you have switched to another field, use **Copy text** in the floating panel or **Copy** in Settings.

The app uses the Windows default microphone and can record for up to two minutes per dictation. Use **… → General** to change the keyboard shortcut, interface language, appearance, Windows startup and the history folder.

**… → General → Save history** controls whether finished dictations and audio file transcripts are saved as UTF-8 files. History starts enabled. Turning it off leaves past files available and lets you continue to insert or copy new text.

## Speech settings and audio files

- **… → Panel and voice → Languages…** opens the language catalog. Select a language and click **Download**, then choose the installed language under **Speech language**. The same choice applies to dictation and audio files. Some languages share a model, such as French and German.
- **Open model file…** installs a compatible local `*.tzf.gz` file offline. QuillPulse verifies its size and checksum before installing it.
- Voice activation starts off. Enable it in **Panel and voice** to start with **“Start dictation”** and finish with **“Stop dictation”** in English. You can edit both phrases and check them with **Test voice commands**. When enabled, the app listens for the start phrase locally even in the tray.
- The panel supports size, transparency and font settings. Drag it to pin it. Hovering makes it fully opaque until the pointer leaves.
- Use the paperclip on the panel or **Transcribe audio file…** in the tray. It accepts WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA and AIFF. The copy button copies the full transcription.

## Build from source

Use Python 3.13 x64 and Node.js 24 x64 on Windows. The app looks for `runtime/node.exe` and also accepts Node.js on `PATH`.

```powershell
git clone https://github.com/angel007111/quillpulse.git
cd quillpulse
python -m pip install -r requirements-build.txt
powershell.exe -NoProfile -File .\setup-assets.ps1
python .\voice_input.py
```

Run `build.ps1` to make the development `VoiceInput.exe`. For the public ZIP and MSI, run `release\build-distribution.ps1 -WixPath <WiX 3.14.1 binaries folder>`. The packages and SHA-256 checksums go in `dist`.

To transcribe a mono, 16-bit, 16 kHz PCM WAV from the command line, run `python .\voice_input.py --wav .\sample.wav --language en`. Use `--language ru` for Russian.

## Third-party components

The first-run setup obtains Python and Node.js from their official sites and PySide6 and PyAV from PyPI. The ZIP and MSI include the TinyASR engine, base model, Silero VAD and their licenses under `assets`. See the [dependency manifest](release/dependencies.json) and the [pinned TinyASR source](https://github.com/dkaraush/tinyasr/tree/c2e03f26442ab2e4b9e14c3919a85eede2f86d84).

Keep the installer or ZIP and a copy of `%LOCALAPPDATA%\VoiceInput\models` to back up your speech models. The bundled engine and base model work if the upstream GitHub repository becomes unavailable. Optional models come from the official Hugging Face repository and can also be installed from a saved copy. [TinyASR models](https://huggingface.co/TelegramMessenger/TinyASR)
