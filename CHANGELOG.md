# Changelog

All notable changes to **FreeFlow** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.3.1] - 2026-12-22

### Added
- **Windows and macOS Support**: Complete platform implementations for Windows 10/11 and macOS 11+ while Linux behaviour stays the same.
  - Platform config, history, cache, model, recording, engine data and log paths in `core/platform.py`.
  - Native hotkeys on Windows and macOS through `pynput`, with platform labels (`Win`, `Cmd`, `Super`) and macOS permission guidance.
  - Recording fallback uses DirectShow on Windows (with Ctrl+Break stop) and AVFoundation on macOS. FFmpeg is found in the app bundle or on PATH.
  - Autostart uses the Windows Run key and a macOS LaunchAgent with `launchctl bootstrap`/`bootout`.
  - HUD window flags use `WS_EX_NOACTIVATE` on Windows and `Qt.Tool` on macOS. Linux KWin scripts, caption match, focus restore and injection are unchanged.
  - Packaging builds Windows (`FreeFlow-Setup-Windows.exe`, `FreeFlow-windows-x64.zip`) and macOS (`FreeFlow-<version>-macOS.dmg`, `FreeFlow-<version>-macOS-universal.tar.gz`) next to the Linux packages.
- **GPU Detection and Maxwell GPU Runtime**: FreeFlow detects CPU cores, RAM and CUDA support and recommends a model for the hardware. On Linux x86_64 Maxwell GPUs (compute 5.0/5.2, glibc 2.39+) it installs a private Python 3.12 runtime, the Maxwell CTranslate2 wheel and CUDA libraries under `~/.local/share/freeflow`. Windows adds the NVIDIA cuBLAS/cuDNN/nvrtc pip libraries. macOS and non-Linux Maxwell GPUs use the CPU with a clear reason.
- **Automatic Offline Engine Install**: Choosing Offline in Preferences downloads the right standalone Python 3.12 runtime and installs `faster-whisper` and its libraries automatically on Linux, Windows and macOS (x86_64 and arm64). No manual pip or Python step is needed.
- **Saved Recording and Retranscribe**: Every finished recording is saved to `last_recording.wav` and replaces the previous one. `Alt+Shift+R` always retranscribes the last saved recording, works after success and for repeated retries, and never deletes the saved audio.
- **Tests**: Platform-mocked Windows and macOS tests, GPU and installer tests, and saved-recording retry tests.

---

## [1.3.0] - 2026-12-21

### Fixed
- **Alt+Shift+R last-recording replay**: Every finished recording now stays in `last_recording.wav` after both successful and failed dictation (new recordings replace the old one). The app no longer deletes the saved recording on success or after a retry, so Alt+Shift+R works from any state and repeated retries work. With no saved recording the HUD shows `No saved recording`. The hotkey listener, signal wiring and HUD states were checked; the deletion in the success and retranscribe-complete paths was the cause.

### Added
- **Windows and macOS Support**: Real Windows and macOS implementations for every OS-specific part, with Linux behaviour unchanged.
  - Platform paths for config, history, cache, models, recordings, engine data and logs in `core/platform.py` (`%APPDATA%/FreeFlow`, `%LOCALAPPDATA%/FreeFlow/cache`, `~/Library/Application Support/FreeFlow`, `~/Library/Caches/FreeFlow`, `%TEMP%/freeflow.log`).
  - Hotkeys use evdev on Linux and pynput on Windows/macOS, with macOS Accessibility and Input Monitoring messages and platform display labels (Cmd/Win/Super).
  - Recording fallback uses ffmpeg DirectShow on Windows (clean Ctrl+Break stop) and ffmpeg AVFoundation on macOS; clear microphone permission errors. FFmpeg discovery checks the app bundle and common platform paths.
  - Autostart uses the Windows Run key and macOS LaunchAgent with `launchctl bootstrap`/`bootout`.
  - HUD uses a Windows `WS_EX_NOACTIVATE` tool window and a macOS `Qt.Tool` panel; Linux Wayland KWin scripts, caption match and focus restore are unchanged.
  - Clipboard fallback on Windows via PowerShell `Set-Clipboard`.
- **Cross-Platform Offline Engine Auto-Install**: The private Python 3.12 runtime downloads the right build for Linux, Windows and macOS (x86_64 and arm64). Windows installs `faster-whisper`, stock CTranslate2 and the NVIDIA cuBLAS/cuDNN/nvrtc pip libraries. macOS uses CPU-only and shows a clear note (no CUDA). Maxwell GPUs outside Linux x86_64 use CPU with a clear reason.
- **Packaging and Builds**: `packaging/freeflow.spec` reads `core/version.py`, bundles the GPU worker and platform hidden imports; `packaging/macos/make_icns.sh` creates the macOS icon; workflows build Linux (.deb, .AppImage, .tar.gz), Windows (`FreeFlow-Setup-Windows.exe`, zip) and macOS (DMG, tar.gz).
- **Platform-Mocked Tests**: Windows and macOS path, runtime URL, CUDA spec, FFmpeg, autostart and hotkey display logic tested on Linux offscreen.
- **Transcriber Interface (`core/transcriber.py`)**: Shared `Transcriber` base class, typed `TranscriptionError` with kinds (`network`, `auth`, `too_large`, `model_missing`, `unknown`), `GroqTranscriber` backend using the existing Groq logic, and a `create_transcriber(config)` factory. Unknown or missing `engine` values fall back to Groq; missing offline engine or model raises `kind="model_missing"` instead of crashing the app.
- **Optional Light Cleanup (`core/cleanup.py`)**: Dependency-free `clean_text()` removes `um` / `uh` fillers and fixes basic sentence capitalization when `cleanup_enabled` is on (default off).
- **New Config Fields**: `engine`, `local_model`, `vad_filter`, `fallback_enabled`, `output_style`, `custom_vocabulary`, `retranscribe_hotkey`, `recording_retention_hours`, and `cleanup_enabled`, all with safe defaults so old config files still load.
- **Offline Engine Core (faster-whisper backend)**:
  - Model catalog in `core/models.py` (tier, Hugging Face repo id, int8 size, hardware note, languages, English-only flag) with all tunable thresholds in one constants block.
  - Hardware detection (`detect_hardware`) with CPU cores, total RAM and a verified CUDA probe in a worker thread with a timeout. Failed, timed out or unsupported GPUs fall back to CPU with a plain reason.
  - Table-driven `recommend_model` with language rules that win over hardware. Medium is a manual choice only; low RAM picks base or tiny with a note.
  - Download manager (`core/download_manager.py`) with per-model state machine (not downloaded, downloading with progress, ready, error, cancelled), disk space check, cancel, delete, partial download cleanup, and injectable downloader. Downloads only start from an explicit user action.
  - Local transcriber (`core/local_transcriber.py`) with lazy `faster-whisper` import, warm model kept loaded, `vad_filter`, `initial_prompt` custom vocabulary and language pass-through. Raises `model_missing` when `faster-whisper` is absent or the model is not downloaded.
  - Speed test (`core/speed_test.py`) with a generated 5-second clip and a warning that suggests the next smaller model when the model is too slow. It never changes the selection.
  - Fallback decision helper (`core/fallback.py`) for network, auth and too-large Groq errors when fallback is enabled and a local model is ready.
  - Models are stored in `~/.cache/freeflow/models` (`$XDG_CACHE_HOME/freeflow/models`).
- **Dependency check on Python 3.14**: `pip install faster-whisper` installs cleanly on Python 3.14.10 (`faster-whisper 1.2.1`, `ctranslate2 4.9.4` cp314 wheel, `onnxruntime 1.32.0` cp314 wheel). The offline engine stays an optional dependency and is not added to `requirements.txt`.
- **Long recording safety**: recordings stream directly to `~/.cache/freeflow/last_recording.wav` (folder `0700`, file `0600`) while recording, so a crash keeps every frame recorded so far. The WAV header is refreshed on every write.
- **Retranscribe hotkey (Alt+Shift+R)**: a second configurable hotkey (`retranscribe_hotkey`, default `alt+shift+r`) re-runs the saved recording through the current engine and injects the text like a normal dictation. It refuses to register when it equals the main hotkey or clashes with a common KDE shortcut. With no saved recording, the HUD shows a short `No saved recording` message.
- **Saved recording retention**: failed transcriptions keep the audio file. `mark_success()` deletes it after the next successful transcription; `cleanup_old(retention_hours)` deletes leftover files older than `recording_retention_hours` (default 24 h) once at app start and never deletes a file that succeeded in the current session before it is marked.
- **Large uploads for Groq**: WAV is encoded to FLAC when `ffmpeg` is available (WAV fallback when not), then split at silences with a small overlap when still above Groq's 25 MB direct-upload limit (verified in Groq docs). Chunks are transcribed in stable order and joined; `TranscriptionError(kind="too_large")` is raised only when no chunking is possible.
- **Roman Urdu / Hinglish Output**: New `core/romanize.py` rule converter and `core/convert.py` wrapper. It turns Devanagari and Urdu script into Latin-script Roman Urdu or Hinglish, keeps English loanwords in English, and uses a Groq Llama model when an API key is set. It falls back to the rules if the Groq call fails, so a dictation never fails.
- **Golden Tests**: `tests/golden/roman_urdu.json` and `tests/golden/hinglish.json` cover 48 realistic sentences for the rules path.
- **Offline Engine Settings UI**: New Engine, Models, Output and Recording sections in Preferences and the Hub settings page.
  - Engine selection between Groq (cloud) and Offline (local models), with a plain hardware recommendation reason line and fallback/VAD toggles.
  - Model manager with one row per model, size, one Recommended badge, quiet status, one action button (Download, Cancel, Select, Delete), a slim in-row progress bar with percentage, and the models folder path.
  - Output style selector (Native script, Roman Urdu, Hinglish) with the active conversion method line and a custom vocabulary field.
  - Recording section with the retranscribe hotkey recorder, retention hours, light cleanup toggle and a Test Speed action with its result line.
- **Onboarding Engine Choice**: After the welcome step, two equal cards choose between Groq (needs API key) and Offline (download a model). The offline step shows the recommended model and size and lets the user pick another. The Groq path is unchanged.
- **HUD Saved and Fallback Hints**: Added the saved-recording retry hint, no-recording hint and offline fallback hint using the existing capsule size, typography and animation. Window flags, caption matching, positioning and focus behavior are unchanged.
- **Theme Tokens**: Added spacing, radius, type scale and interactive state tokens plus styles for tabs, group boxes, model rows, recommended badges, status labels and progress bars.
- **Offline Fallback Wiring**: After a Groq network, auth or too-large error, `app.py` checks `core.fallback.should_fall_back` and the downloaded local model, runs `LocalTranscriber` in a background worker, and shows the HUD fallback hint (`Using offline model`).

### Changed
- **App Transcription Path**: `app.py` now obtains its backend through `create_transcriber(config)` and caches it until settings change; `GroqWorker` accepts the shared transcriber while keeping its existing signals and recovery buffer. Custom vocabulary is passed as the Groq transcription `prompt` when the Groq backend is active.
- HUD error text for a saved recording now reads `Saved. Alt+Shift+R to retry` (helper `core.recording_store.saved_retry_message()`), while the Retry and Solutions buttons stay available.
- **Documentation**: README notes that Hindi/Urdu mode for Pakistani Urdu speech is untested on real audio and needs a `small` or larger model.
- **Preferences Dialog Styling**: The Preferences dialog now uses the shared FreeFlow stylesheet, escaped tab mnemonics and a resizable layout with scrollable new tabs.
- **Language and Output Style Pass-Through**: The transcription call receives `language=transcription_language(output_style)` (`roman_urdu` -> `ur`, `hinglish` -> `hi`). Completed text runs through `convert_text(output_style, config)` before history and injection. The UI adapters in `ui/engine_ui.py` call the merged `recommend_model`, `DownloadManager` `ModelState` and `core.convert.active_method` APIs.
- **HUD Error Text**: The error capsule uses `core.recording_store.saved_retry_message()` only when a saved recording exists; the Retry and Solutions buttons stay available.

---

## [1.2.4] - 2026-12-21

### Fixed
- **Wayland HUD Position & Focus (KDE Plasma)**: KWin reports the HUD caption as `FreeFlow HUD — FreeFlow` because the app sets a display name. The KWin helper scripts now match the `FreeFlow HUD` caption prefix, so the bubble moves to the bottom center, stays above other windows, and returns keyboard focus to the user's previous window.
- **Wayland Text Injection**: Clipboard paste via `/dev/uinput` Ctrl+V now works reliably. On Wayland the dictated text stays on the clipboard (old clipboard is not restored), and on other platforms the clipboard restore waits 1.5 s, so stale clipboard text is never pasted.
- **Honest Injection Logs**: Removed the misleading "Injected text successfully" log lines; uinput logs now say delivery is not verified.
- **Desktop Launcher Protection**: Autostart and desktop launcher helpers now use the AppImage path only when it is actually FreeFlow, so an unrelated AppImage environment variable cannot corrupt the launcher.

---

## [1.2.3] - 2026-11-13

### Changed
- **Anti-Slop Design & UI Unslop**:
  - Eliminated emoji pills (`🔁`), exclamation marks (`Injected!`), and promotional hype across HUD, Tray, Dashboard, Onboarding, and Dialogs.
  - Replaced hardcoded teal and slate hex values with unified obsidian design tokens (`#000000`, `#0E0E12`, `#18181C`, `#26262E`, `#5AB4FF`, `#00E676`, `#D500F9`).
  - Scoped QSS stylesheet rules so `QScrollArea` does not strip inner card backgrounds, borders, or hover highlights.
  - Added text elision with font metrics in the floating HUD capsule to prevent collision between long error descriptions and action pills.
  - Streamlined Onboarding Step 1 by eliminating redundant in-page CTA buttons, establishing the bottom bar `Continue →` button as the sole primary action.
  - Escaped ampersands in dialog navigation buttons (`Network && Proxy`) to prevent Qt shortcut mnemonic underline artifacts.
  - Formatted tactile keyboard shortcuts (`QLabel.Keycap`) with monospace typography and subtle bottom elevation.

---

## [1.2.2] - 2026-10-27

### Fixed
- **Terminal & Application Menu Launch Activation**:
  - Removed faulty `INVOCATION_ID` check in `app.py` that incorrectly identified manual terminal and desktop launcher invocations under systemd user sessions (GNOME, Pop!_OS, KDE) as boot autostart instances.
  - Ensured manual launches consistently present the main window immediately or forward the `ACTIVATE` IPC signal to bring background daemons to the foreground.
  - Resolved an `IndentationError` in `ui/onboarding.py` caused by a duplicate string delimiter.
- **Silent Background Startup on Boot**:
  - Eliminated dual-autostart race condition on Linux where both `freeflow.service` (systemd) and `freeflow.desktop` (XDG autostart) launched concurrently at login, causing the second instance to erroneously activate the first instance's window.
  - Hardened single-instance guard so any instance launched with `--autostart` or `--minimized` exits silently without sending an `ACTIVATE` signal to the running daemon.
  - Cleaned up redundant systemd user services in favor of standard XDG desktop autostart specification.
- **Taskbar / System Tray Click Behavior**:
  - Resolved duplicate `_on_tray_activated` event handler in `SystemTrayController` that previously routed double-clicks to preferences instead of the main app.
  - Standardized tray activation: Double-clicking and single-clicking the system tray icon now consistently opens and presents the FreeFlow Hub window, while right-clicking opens the default context menu.

### Added
- **Brand Logo Standardization & FreeFlow Pocket Visual Parity**:
  - Standardized official logo in `assets/logo.svg` featuring transparent background and dynamic cyan-to-azure flow pulses (`#32FFE4` to `#0072DA`).
  - Rendered high-resolution transparent icons (`assets/icon.png`, `assets/logo.png`, and multi-res `assets/icon.ico`) for window icons, desktop docks, and taskbar shells while preserving microphone recording glyphs.
  - Defined universal design tokens in `core/theme.py` and documented system in `DESIGN.md` matching FreeFlow Pocket (Android): pitch-black obsidian (`#000000`), elevated surfaces (`#0E0E12`), card elevation (`#18181C`), hairline borders (`#26262E`), signature Electric Azure (`#5AB4FF`), emerald recording (`#00E676`), and vivid violet (`#D500F9`).
  - Added official brand logo and dedicated **FreeFlow for Android (FreeFlow Pocket)** companion section to `README.md`.
- **Audio Preservation & Zero-Loss Recovery Buffer**:
  - Recorded audio from long dictations (e.g., 5–10+ minutes) is now automatically preserved in a persistent temporary recovery cache (`get_recovery_audio_path()`).
  - If transcription fails due to network dropouts, firewall blocks, or Groq API rate limits, the recorded audio is never lost.
  - Added interactive **"Retry Transcription with Saved Audio"** affordances across:
    - **Floating HUD Capsule**: Contextual `[🔁 Retry]` button appears directly alongside `[Solutions →]` in error state.
    - **Troubleshooting & Solutions Dialog**: Dedicated **Saved Audio Recovered** card displaying recording duration and file size, with direct `[🔁 Retry Transcription Now]` and `[💾 Export Audio (.wav)...]` actions.
    - **System Tray Menu**: Dynamic `🔁 Retry Last Audio Transcription (Mm SSs)...` context menu action.
    - **Dashboard Hero Card**: Obsidian emerald retry button appearing immediately under the Voice Orb when recovery audio is cached.

## [1.2.1] - 2026-10-23

### Added
- **Common Troubleshooting & Help Guide**:
  - Replaced permanent error displays with a browsable **Common Troubleshooting & Help** guide accessible via Preferences and System Tray.
  - Interactive topic pills allowing users to review setup instructions and fixes for:
    - 🔑 **API Key**: Obtaining free keys from Groq Console, format validation, and test connection.
    - 🌐 **Firewall & Network**: Windows Defender / Antivirus rule guidance, proxies, and HTTPS connectivity.
    - 🎙️ **Microphone**: Input hardware selection, unmuting, and system permissions.
    - 📋 **Clipboard**: Automatic active text box paste vs. desktop fallback behavior.
    - ⏱️ **Rate Limits**: Quotas, cooldowns, and speech recognition model switching.
  - **On-Demand Error Flow Simulator**: Added a `[Test Error Flow ▾]` tool inside the guide allowing users to simulate errors (API key, Network, Microphone) and verify the HUD capsule and desktop notification flows on demand.
- **Dynamic Context-Aware Error Solutions**:
  - When an error occurs during dictation, the HUD capsule presents `[View Solutions →]`, opening the guide directly focused on the active issue.
  - Closing or accessing the menu later restores the clean, common guide without permanently showing past errors.
- **Smart Active Text Box Detection & Clipboard Fallback**:
  - Cross-platform active input field detection (`core/injector.py`) across Windows (`GetGUIThreadInfo`), macOS (`AXFocusedUIElement`), and Linux (desktop/dock filtering).
  - **If active text box is focused**: Injects text directly into the focused field and restores the user's prior clipboard buffer (transcribed text is NOT left on the clipboard).
  - **If no text box is focused**: Avoids blind keystroke emission, copies transcribed text directly to the system clipboard, and displays `"Copied to clipboard (no text box active)"` on the HUD capsule.

## [1.2.0] - 2026-10-23

### Added
- **Audio Input Device (Microphone) Selection**:
  - Direct hardware microphone selection in Preferences and Main Window Hub.
  - Dynamic discovery of audio devices using `sounddevice` with a real-time `[Refresh Devices]` scanner.
  - Safe automatic fallback to system default if an external USB/Bluetooth microphone is unplugged.
- **Automated GitHub Release Auto-Updater**:
  - Automatic background update checks against GitHub Releases API on startup.
  - User-configurable update behavior:
    - **Auto-Update**: Background silent asset download with prompt to restart when ready.
    - **Ask Before Updating**: Desktop notification when a new version is published with one-click update & restart.
  - Zero-friction in-place self-replacement across Linux (AppImage & Git), Windows (Setup EXE), and macOS.
  - In-app interactive update notification banner in the Desktop Hub header.
- **Startup Minimize on Boot Fix**:
  - Resolved issue where FreeFlow popped up on boot even when "Start minimized to system tray on boot" was selected.
  - Unified cross-platform autostart engine (`core/autostart.py`) managing XDG Autostart, systemd user services, Windows Run registry, and macOS LaunchAgents.

## [1.1.0] - 2026-10-21

### Added
- **Cross-Platform Support for Windows & macOS**:
  - Native Windows executable and Inno Setup installer (`FreeFlow-Setup-Windows.exe`).
  - Native macOS application bundle and disk image (`FreeFlow-1.1.0-macOS.dmg`).
  - Official Linux AppImage portable bundle (`FreeFlow-1.1.0-x86_64.AppImage`).
  - GitHub Actions automated multi-platform release CI/CD pipeline.

## [1.0.0] - 2026-10-21

### Initial Public Release

Welcome to the first official release of **FreeFlow for Linux**, an open-source, private, sub-second (~300ms) voice-to-text dictation application built as a native Linux alternative to macOS Wispr Flow and Superwhisper.

### Added
- **Sub-Second Groq Whisper Engine**: Powered by Groq LPUs running `whisper-large-v3` for speech transcription in ~300ms without GPU or battery drain.
- **Out of the Box Experience (OOBE) Wizard**:
  - 4-step setup wizard automatically triggered on first launch or via `app.py --setup`.
  - Step 1: Architectural comparison vs macOS tools and cloud APIs.
  - Step 2: Groq API key setup with direct console links and real-time connection test.
  - Step 3: Global hotkey configuration with interactive key capture.
  - Step 4: System login autostart, minimize to tray, and close-to-tray settings.
- **Inky Desktop Hub Window**:
  - Raycast/Linear design aesthetic with pure-near-black surfaces (`#08090b`).
  - Breathing interactive Voice Orb with radial light diffusion reacting to microphone levels.
  - Handcrafted vector glyph navigation (`SidebarNavItem`) with active indicators and dynamic transcript count badges.
  - Apple-style tactile monospace keyboard badges (`[Alt]` `[R]`).
  - Open 3-column stats cards: Total Dictations, Words Spoken, and Engine Latency.
- **Wispr Flow Floating HUD Capsule**:
  - Non-focus-stealing floating pill overlay with animated harmonic audio waveforms.
  - Draggable positioning and smooth state transitions (`Listening`, `Transcribing`, `Done`).
- **Universal Linux Cursor Injection**:
  - Native Wayland injection via `wl-clipboard` and `wtype`.
  - Native X11 injection via `xclip` and `xdotool`.
  - Automatic clipboard preservation and restoration.
- **Interactive Shortcut Recorder**:
  - Physical key-capture widget allowing users to press any shortcut combination (e.g. `Alt + R`, `Ctrl + Space`, `F9`).
  - Supports both **Toggle Mode** (tap to start, tap to finish) and **Hold-to-Talk** (push-to-talk).
- **Private Local Dictation History**:
  - Transcripts stored locally on device at `~/.config/freeflow/history.json`.
  - Filter and search bar, word counts, and instant copy with tactile feedback (`"Copied!"`).
  - Discreet ghost action (`Clear All`) with safety confirmation guard.
- **Single-Instance IPC Enforcement**:
  - `QLocalServer`/`QLocalSocket` guard preventing duplicate background processes.
  - Raising the existing window when clicked from the application launcher.
- **Multi-Distribution System Installer**:
  - [`setup.sh`](setup.sh) supporting Ubuntu/Debian, Arch Linux, Fedora, openSUSE, Alpine, Void, and Gentoo.
  - Automatically launches FreeFlow in Setup Mode upon completing installation.
  - Systemd user service (`freeflow.service`) for background autostart.
