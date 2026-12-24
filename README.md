# FreeFlow

Press a hotkey, speak, and your words land in the text box that has focus.

[![License: MIT](https://img.shields.io/badge/License-MIT-lightgrey?style=flat-square)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/Platform-Linux%20%7C%20Windows%20%7C%20macOS-2b2b2b?style=flat-square)](#install-and-run)
[![Latest release](https://img.shields.io/github/v/release/BheeshamKS/FreeFlow?style=flat-square&label=release)](https://github.com/BheeshamKS/FreeFlow/releases/latest)

![FreeFlow hub window with the Dictation dashboard](docs/images/hub-dashboard.png)

## What it is

FreeFlow is a desktop voice dictation app for Linux, Windows, and macOS. Press a global shortcut, speak, and the transcript is typed into the focused text box. Audio is sent to Groq Whisper for transcription, or processed on your computer with an optional offline engine. History, settings, and saved recordings stay on your device.

## Features

- **Global hotkey and floating HUD.** The default shortcut is `Alt + R` in toggle mode (press to start, press again to stop). Hold-to-talk is available in Settings. A draggable capsule shows live audio levels and status without taking focus.
- **Retry the last recording with `Alt + Shift + R`.** Every finished recording is saved as `last_recording.wav` and is kept after success and after failure. `Alt + Shift + R` retranscribes that saved audio with the current engine and pastes the result. Repeated retries work; a new recording replaces the previous file.
- **Saved history.** Every transcript is stored locally in `history.json` (up to 200 entries). The History view supports search, copy, clear, and word counts. The dashboard shows total dictations, words spoken, and the active engine.
- **GPU support when available.** FreeFlow checks CPU cores, RAM, and CUDA support, recommends a local model for the hardware, and uses a working NVIDIA GPU for offline transcription. Maxwell GPUs (compute 5.0/5.2) on Linux x86_64 get a private runtime with the Maxwell CTranslate2 wheel and CUDA libraries. macOS and unsupported GPUs fall back to CPU and show the reason in the Engine card.
- **Automatic dependency install for the offline engine.** Choosing Offline or clicking Download installs `faster-whisper` into the app environment, a user folder, or a private virtual environment. No sudo and no manual `pip` step are needed. Windows and macOS frozen builds download a standalone Python 3.12 runtime first. Models download only when you click Download.
- **Engine and model choice.** Use Groq cloud (default `whisper-large-v3`) or local faster-whisper models from Tiny to Large v3. The Models card offers Download, Cancel, Select, and Delete. The Engine card adds optional local fallback when Groq fails and voice detection (VAD) for offline audio.
- **Output and recording controls.** Choose Native script, Roman Urdu, or Hinglish output, add custom vocabulary, set the retranscribe hotkey, set saved-recording retention, enable light cleanup, and run a local model speed test.
- **Settings cards.** The Settings page contains cards for hotkey, microphone, startup, updates, Groq API key, Engine, Models, Output, Recording, setup wizard, troubleshooting, and quit. Changes save as you edit them.
- **Long recording safety.** Audio streams to disk while you speak. Large Groq uploads are converted to FLAC when FFmpeg is available and split under Groq's 25 MB limit.
- **Linux, Windows, and macOS.** Global hotkeys use `evdev` on Linux and `pynput` on Windows and macOS. Text injection uses native tools on each platform. Autostart uses XDG desktop entries, the Windows Run key, or a macOS LaunchAgent.
- **Local and lightweight.** Settings and history are stored locally. Groq mode uses cloud transcription only; offline mode runs on the machine. The app checks GitHub Releases for updates and can update itself in place.

### HUD states

| Recording | Transcribing |
| --- | --- |
| ![HUD capsule while recording](docs/images/hud-recording.png) | ![HUD capsule while transcribing](docs/images/hud-transcribing.png) |

When a transcription fails, the recording stays on disk and the HUD shows `Saved. Alt+Shift+R to retry`. If local fallback runs, the HUD shows `Using offline model`.

### First-run setup

![FreeFlow setup wizard on the speech engine choice step](docs/images/onboarding-engine.png)

The setup wizard runs on first launch when there is no saved Groq API key or setup is not complete. It asks for the speech engine (Groq or Offline), the API key or offline model, the shortcut and recording mode, and startup preferences. Run it again from Settings or with `--setup`.

### Settings

![FreeFlow Settings with the Engine and Models cards](docs/images/settings-engine-models.png)

![FreeFlow Settings with the Output and Recording cards](docs/images/settings-output-recording.png)

### History and saved-audio retry

![FreeFlow History view with search and copy controls](docs/images/history.png)

![Troubleshooting view with a recovered saved recording and retry button](docs/images/retry-dialog.png)

## How it works

1. You press the dictation hotkey (`Alt + R` by default) or click the Voice Orb. The hotkey listener starts the recorder.
2. The recorder captures mono audio at 16 kHz and streams it to `last_recording.wav` in the cache folder. Audio levels drive the HUD waveform.
3. Press the hotkey again, or release it in hold-to-talk mode, to stop. The saved WAV is kept for retries.
4. The transcriber sends the audio to Groq Whisper, or to the local faster-whisper model when Offline is selected. Large Groq uploads are split; optional output conversion, light cleanup, or Groq LLM formatting runs after transcription. If local fallback is on and a local model is ready, a Groq network, auth, or size error uses the local model.
5. The injector checks for an active text box. If one has focus, it pastes or types the text there. If no text box has focus, it copies the text to the clipboard and says so on the HUD. On Wayland the transcript stays on the clipboard; on other platforms the previous clipboard is restored after a short delay.
6. The transcript is added to local history and the HUD shows Done.

```mermaid
flowchart LR
    A[Hotkey or Voice Orb] --> B[Recorder]
    B --> C[last_recording.wav]
    B --> D[HUD waveform]
    C --> E{Engine}
    E -->|Groq| F[Groq Whisper]
    E -->|Offline| G[faster-whisper on CPU or GPU]
    F --> H[Optional output conversion and cleanup]
    G --> H
    H --> I{Text box focused?}
    I -->|Yes| J[Paste or type into active app]
    I -->|No| K[Copy to clipboard]
    J --> L[Save to history]
    K --> L
```

## Install and run

Download a release build from the [latest release](https://github.com/BheeshamKS/FreeFlow/releases/latest). Release downloads do not need `sudo` (the `.deb` package uses your normal package manager).

### Linux

| File | How to run |
| --- | --- |
| `FreeFlow-1.3.1-x86_64.AppImage` | `chmod +x FreeFlow-1.3.1-x86_64.AppImage` then run it. |
| `FreeFlow-1.3.1-linux-x86_64.tar.gz` | Extract and run the `freeflow` binary. |
| `freeflow_1.3.1_amd64.deb` | Install with your package manager, then run `freeflow`. |

From source:

```bash
git clone https://github.com/BheeshamKS/FreeFlow.git && cd FreeFlow && ./setup.sh
```

`setup.sh` creates `.venv`, installs the Python packages, offers to install system packages with your distro package manager (this uses `sudo`), adds you to the `input` group for `evdev` hotkeys if needed, and starts the setup wizard. You can install the system packages with your own package manager instead.

### Windows

Download `FreeFlow-Setup-Windows.exe` and run it, or unzip `FreeFlow-windows-x64.zip` and run the executable. Standard user permissions are enough.

From source in PowerShell:

```powershell
git clone https://github.com/BheeshamKS/FreeFlow.git; cd FreeFlow; .\setup.ps1
```

`setup.bat` runs the same script. The script creates `.venv`, installs the Python requirements, creates `freeflow.cmd`, and starts the setup wizard.

### macOS

Download `FreeFlow-1.3.1-macOS.dmg`, open it, and drag **FreeFlow** to Applications, or extract `FreeFlow-1.3.1-macOS-universal.tar.gz`. Grant **Accessibility** (global hotkey and text injection), **Input Monitoring** (global hotkey), and **Microphone** permissions when macOS asks.

From source:

```bash
git clone https://github.com/BheeshamKS/FreeFlow.git && cd FreeFlow && ./setup-mac.sh
```

`setup-mac.sh` uses Homebrew for PortAudio and FFmpeg if Homebrew is present, creates `.venv`, installs the Python requirements, adds `~/.local/bin/freeflow`, and starts the setup wizard.

### Groq API key

Groq mode needs a free API key. Create one at [console.groq.com/keys](https://console.groq.com/keys), then enter it in the setup wizard or in **Settings → Groq Cloud Speech Engine** and click **Test Connection**. Do not put the key in this README, issues, or commits. Offline mode needs no API key.

### What downloads on first run

- **Groq mode:** no model or runtime download. The app only checks for updates in the background.
- **Offline engine:** choosing Offline or clicking Download starts the install: `faster-whisper` and `av<19` into the user environment, plus NVIDIA CUDA libraries when a supported GPU is found. Frozen Windows and macOS builds download a standalone Python 3.12 runtime into the app data folder. Linux Maxwell GPUs download a private Python 3.12 runtime, the Maxwell CTranslate2 wheel, and CUDA/OpenBLAS libraries under `~/.local/share/freeflow`.
- **Local models:** downloaded into the cache `models` folder only when you click Download in the Models card.

### What stays a system package

- **Audio:** PortAudio (`libportaudio2`/`portaudio`) for `sounddevice`, or a recording fallback tool (`parecord`, `arecord`, or `ffmpeg`). Microphone permission is managed by the OS.
- **Linux keyboard and clipboard tools:** `wl-clipboard` and `wtype` on Wayland, `xclip` and `xdotool` on X11, and membership in the `input` group for `evdev` global hotkeys. Wayland injection also tries `/dev/uinput`, which must be writable by your user.
- **FFmpeg (optional):** used to convert large Groq uploads to FLAC; without it FreeFlow uploads WAV and splits the file.
- **Desktop notifications (optional):** `notify-send` on Linux, or the native notification fallback.

## Usage

| Action | Default | Notes |
| --- | --- | --- |
| Start or stop dictation | `Alt + R` | Toggle mode. Hold-to-talk is an option in Settings. |
| Retranscribe saved recording | `Alt + Shift + R` | Configurable in the Recording card. Works after success and failure. |
| Start or stop from the UI | Click the Voice Orb or use the tray menu | The tray menu also has Preferences, Check for Updates, Troubleshooting, View Recent Log, and Quit. |
| Open Settings | Settings in the Hub sidebar, or `--settings` | Changes save automatically. |
| Run setup again | Launch Setup Wizard in Settings, or `--setup` | |

### Settings walkthrough

Open **Settings** in the Hub sidebar. The page has these cards:

1. **Global Dictation Hotkey:** record a new shortcut with Record Shortcut, reset to `Alt + R`, and choose Toggle mode or Hold-to-Talk.
2. **Audio & Microphone Device:** pick System Default Microphone or a detected device. Click Refresh Devices after plugging in a USB or Bluetooth microphone.
3. **Startup & Window Behavior:** start on login, start minimized to the tray, close to tray, and show the floating HUD.
4. **Software Updates:** check on startup, choose Auto-update or Ask before updating, and run Check for Updates Now.
5. **Groq Cloud Speech Engine:** enter or reveal the API key and run Test Connection.
6. **Engine:** choose Groq (cloud) or Offline (local models). Shows the engine install status, hardware recommendation reason, local fallback, and VAD.
7. **Models:** shows the catalog with size, notes, and a Recommended badge. Download, cancel, select, or delete a model. The models folder path is shown at the bottom.
8. **Output:** choose Native script, Roman Urdu, or Hinglish. A helper line says whether conversion uses Groq or offline rules. Add custom vocabulary separated by commas.
9. **Recording:** set the retranscribe hotkey, keep failed recordings for 1 to 720 hours (default 24), enable light cleanup, and run Test Speed for the selected local model.
10. **First-Time Setup Guide, Common Troubleshooting & Help, Application Control:** re-run onboarding, open the help guide, or quit FreeFlow.

## Configuration

### Storage locations

| Item | Linux | Windows | macOS |
| --- | --- | --- | --- |
| Settings | Qt QSettings (`FreeFlow`/`FreeFlow`) | Qt QSettings | Qt QSettings |
| History and `.env` | `$XDG_CONFIG_HOME/freeflow` or `~/.config/freeflow` | `%APPDATA%\FreeFlow` | `~/Library/Application Support/FreeFlow` |
| History file | `history.json` in the config folder | `history.json` in the config folder | `history.json` in the config folder |
| Saved recording and models | `$XDG_CACHE_HOME/freeflow` or `~/.cache/freeflow` | `%LOCALAPPDATA%\FreeFlow\cache` | `~/Library/Caches/FreeFlow` |
| Saved recording file | `last_recording.wav` in the cache folder | `last_recording.wav` in the cache folder | `last_recording.wav` in the cache folder |
| Offline engine and runtime data | `~/.local/share/freeflow` | `%LOCALAPPDATA%\FreeFlow` | `~/Library/Application Support/FreeFlow` |
| Log | `/tmp/freeflow.log` | `%TEMP%\freeflow.log` | `/tmp/freeflow.log` |

### Environment variables

- `GROQ_API_KEY`: API key for Groq mode. FreeFlow reads it from the environment or from a `.env` file in the config folder, the current folder, or the repository root. A key saved in Settings takes priority.
- `FFMPEG_AUDIO_DEV`: overrides the FFmpeg input device string used by the Windows/macOS recorder fallback.
- Standard path and session variables: `HOME`, `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `APPDATA`, `LOCALAPPDATA`, `APPIMAGE`, `WAYLAND_DISPLAY`, `XDG_SESSION_TYPE`, and `XDG_CURRENT_DESKTOP`/`KDE_FULL_SESSION`.
- Standard proxy variables such as `HTTP_PROXY` and `HTTPS_PROXY` are honored by the Groq client on restricted networks.

### Choosing GPU or CPU

There is no manual GPU/CPU switch. FreeFlow checks the hardware and uses a GPU only when the CUDA check passes; otherwise it runs on CPU and shows the reason in the Engine card. The Models card marks the recommended model for your CPU, RAM, and GPU.

- With a working NVIDIA GPU, Offline mode uses CUDA and the recommended model is usually `large-v3-turbo`.
- On a CPU-only machine, FreeFlow uses CPU inference (`small` or `base` are recommended) and the speed test reports whether the model is fast enough.
- macOS always uses CPU. Maxwell GPUs outside Linux x86_64 use CPU and show a clear reason.
- To keep CPU load low, use Groq cloud or a smaller offline model. Delete unused models from the Models card.

## Troubleshooting

**Dictation does not paste on Wayland.** FreeFlow tries `/dev/uinput` first, then `wl-copy`/`wtype`, then X11 tools. Make sure `/dev/uinput` is writable by your user and install `wl-clipboard` and `wtype`. If no text box is focused, FreeFlow copies to the clipboard instead of pasting and shows that on the HUD. Press `Ctrl + V` to paste.

**The global hotkey does nothing on Linux.** `evdev` needs read access to input devices. Add your user to the `input` group and log out and back in:

```bash
sudo usermod -aG input $USER
```

**The hotkey or text injection does nothing on macOS.** Grant Accessibility, Input Monitoring, and Microphone permissions in System Settings → Privacy & Security, then restart FreeFlow.

**Recording is empty or no microphone is found.** Open Settings → Audio & Microphone Device, click Refresh Devices, and select your microphone. Check that the microphone is not muted and that the OS allows microphone access. On Linux, install PortAudio or one of `parecord`, `arecord`, or `ffmpeg`.

**The offline engine will not start or reports missing dependencies.** Open Settings → Engine, keep Offline selected, and use Try again if the install failed. The engine installs into your user folders without sudo. If the card asks for a restart, click Restart FreeFlow. You can also switch to Groq while you fix it.

**A recording failed and you do not want to speak again.** The audio is kept in `last_recording.wav`. Press `Alt + Shift + R`, or open the HUD error / Troubleshooting guide and use Retry Transcription with Saved Audio. You can also export the WAV from that dialog. New recordings replace the old file, and the Recording card controls how long old audio is kept.

**Groq rate limit, network, or firewall error.** Wait 30 to 60 seconds for rate limits, then retry with `Alt + Shift + R`. Check that `api.groq.com:443` is reachable and allow FreeFlow or Python through your firewall or proxy. If local fallback is enabled and a suitable model is downloaded, FreeFlow can transcribe the saved audio locally.

**A model is missing or unavailable.** Open Settings → Models and download the model, or choose another model. In Groq mode, select a supported Whisper model in AI & Audio. If no saved recording exists, the retry hotkey shows `No saved recording to retry`.

More help is built into the app under **Common Troubleshooting & Help**, and the log is at `/tmp/freeflow.log` on Linux and macOS or `%TEMP%\freeflow.log` on Windows.

## Development

Run the unit tests offscreen:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

No linter configuration is checked in; follow PEP 8.

Build installers with PyInstaller:

```bash
pip install -r requirements.txt pyinstaller
pyinstaller packaging/freeflow.spec --distpath dist --workpath build -y
```

Platform packaging scripts live in `packaging/`. The GitHub Actions workflow `.github/workflows/release.yml` builds Linux (`.deb`, AppImage, tar.gz), Windows (Setup EXE, zip), and macOS (DMG, tar.gz) assets on `v*` tags.

Project layout:

- `app.py`: application entry point, signal wiring, recording and retry flow.
- `core/`: configuration, audio recorder, transcriber backends, Groq client, model catalog, engine installer, GPU support, text injection, history, updates, and platform paths.
- `ui/`: Hub window, HUD capsule, setup wizard, settings sections, shortcut recorder, tray, and troubleshooting dialog.
- `tests/`: offscreen unit tests.
- `packaging/`: PyInstaller spec and platform build scripts.
- `docs/images/`: screenshots used in this README.

## Contributing

Report bugs and request features in [GitHub Issues](https://github.com/BheeshamKS/FreeFlow/issues). Include your OS, Linux display session (Wayland or X11), FreeFlow version, and relevant log lines. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, branch naming, and pull request guidelines.

## License

FreeFlow is released under the [MIT License](LICENSE).

## Credits

Built by [BheeshamKS](https://github.com/BheeshamKS). FreeFlow uses PyQt6, the Groq API, Whisper, faster-whisper/CTranslate2, FFmpeg (optional), and Python packaging libraries. The Android companion is [FreeFlow Pocket](https://github.com/BheeshamKS/FreeFlow-Pocket); its releases are at [FreeFlow-Pocket releases](https://github.com/BheeshamKS/FreeFlow-Pocket/releases/latest).
