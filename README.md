# QuillPulse

**English** · [Русский](README.ru.md)

[![Download QuillPulse for Windows](https://img.shields.io/github/v/release/angel007111/voice-input-pc?label=Windows%20Download&logo=github&style=for-the-badge)](https://github.com/angel007111/voice-input-pc/releases/latest)

QuillPulse is a free offline voice input app for Windows, based on TinyASR. Dictate into the active text field, or open a local audio file and copy its transcription. The interface and recognition language can be set independently to English or Russian.

## Download

The [latest release](https://github.com/angel007111/voice-input-pc/releases/latest) contains these options.

| File | How to start |
| --- | --- |
| `*-Windows-Portable.zip` | Extract the whole folder somewhere writable. Double-click `QuillPulse.exe`. |
| `*-Windows.msi` | Install for your Windows account. Open **QuillPulse** from the Start menu. |

Both packages select native dependencies for Windows x64 (Intel or AMD) or Windows ARM64. The first launch needs an internet connection to download the local model and supporting components. After setup, dictation and file transcription run offline.

## Dictation

1. Place the caret in the text field where you want the result and press **Alt + Space** to begin.
2. Watch recognition update in the floating panel. Press **Alt + Space** again or select the arrow to finish and insert the result. Select **×** to cancel.
3. If you have switched to another field, use **Copy text** in the floating panel or **Copy** in Settings.

The app uses the Windows default microphone and can record for up to two minutes per dictation. Use **… → General** to change the keyboard shortcut, interface language, appearance, Windows startup and the history folder.

## Speech settings and audio files

- **… → Panel and voice → Speech language** selects English or Russian for microphone and file transcription. Each language remembers its own start and stop phrases.
- Voice activation starts off. Enable it in **Panel and voice** to start with **“Start dictation”** and finish with **“Stop dictation”** in English. You can edit both phrases and check them with **Test voice commands**. When enabled, the app listens for the start phrase locally even in the tray.
- The panel supports size, transparency and font settings. Drag it to pin it. Hovering makes it fully opaque until the pointer leaves.
- Use the paperclip on the panel or **Transcribe audio file…** in the tray. It accepts WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA and AIFF. The copy button copies the full transcription. Finished text is saved locally as UTF-8 by default.

## Build from source

Use Python 3.13 x64 and Node.js 24 x64 on Windows. The app looks for `runtime/node.exe` and also accepts Node.js on `PATH`.

```powershell
git clone https://github.com/angel007111/voice-input-pc.git
cd voice-input-pc
python -m pip install -r requirements-build.txt
powershell.exe -NoProfile -File .\setup-assets.ps1
python .\voice_input.py
```

Run `build.ps1` to make the development `VoiceInput.exe`. For the public ZIP and MSI, run `release\build-distribution.ps1 -WixPath <WiX 3.14.1 binaries folder>`. The packages and SHA-256 checksums go in `dist`.

To transcribe a mono, 16-bit, 16 kHz PCM WAV from the command line, run `python .\voice_input.py --wav .\sample.wav --language en`. Use `--language ru` for Russian.

## Third-party components

The ZIP and MSI bootstrapper obtains Python and Node.js from their official sites, PySide6 and PyAV from PyPI, and the TinyASR engine and model from a pinned revision. The [dependency manifest](release/dependencies.json) lists download URLs and SHA-256 hashes. Their licenses are available alongside the installed components under `runtime`. [TinyASR source revision](https://github.com/dkaraush/tinyasr/tree/39021c5372df3d311c9968583c60331e03ab097b)
