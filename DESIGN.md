# FreeFlow Universal Design System

The unified visual design language for **FreeFlow (Desktop)** and **FreeFlow Pocket (Android)**.

Built on an **Inky Obsidian Glass** aesthetic: pitch-black (`#000000`) canvases, subtle hairline boundaries (`#26262E`), electric azure brand accents (`#5AB4FF`), and dynamic acoustic state lighting.

---

## 1. Brand Identity & Official Logo

The official FreeFlow logo mark features three dynamic vertical flow pulses with rounded caps, colored in a vibrant dual-tone gradient from Electric Cyan to Flow Azure:

- **Vector Master**: `assets/logo.svg`
- **Gradient Start**: `#32FFE4` (Electric Cyan)
- **Gradient End**: `#0072DA` (Deep Flow Azure)
- **Transparent Background**: Standardized for seamless integration across light and dark shells, desktop application docks, taskbars, and Android app launchers.

```
       ┌──┐
       │  │           ┌──┐
       │  │           │  │           ┌──┐
       │  │           │  │           │  │
       │  │           │  │           │  │
       └──┘           │  │           │  │
                      └──┘           └──┘
     Pulse 1        Pulse 2        Pulse 3
```

---

## 2. Color Palette Tokens

| Token Name | Hex / RGBA | Role / Usage |
| :--- | :--- | :--- |
| **`DarkBackground`** | `#000000` | Pure pitch-black canvas background; 0% OLED battery burn. |
| **`DarkSurface`** | `#0E0E12` | Obsidian surface elevation: sidebars, navigation bars, headers. |
| **`DarkCard`** | `#18181C` | Elevated cards, list containers, form inputs, dialog bodies. |
| **`DarkCardHover`** | `#222228` | Interactive card hover elevation. |
| **`DarkCardBorder`** | `#26262E` | Subtle 1px hairline border separating cards and structural panels. |
| **`DarkCardBorderHover`** | `#3B3B48` | Interactive focus and hover border highlight. |
| **`PrimaryBlue`** | `#5AB4FF` | FreeFlow Signature Electric Azure; primary buttons, active tabs, focus rings. |
| **`PrimaryBlueGlow`** | `rgba(90, 180, 255, 0.20)` | Diffuse ambient light aura for the Voice Orb and HUD. |
| **`AccentGreen`** | `#00E676` | Active microphone recording, successful injection, online connection. |
| **`AccentViolet`** | `#D500F9` | AI post-processing, Whisper transcription, LLM grammar formatting. |
| **`AccentGold`** | `#FFD600` | Warning badges, rate limits, cooldown notices. |
| **`AccentRed`** | `#FF5252` | Error alerts, failed transcription diagnostics, destructive actions. |
| **`TextPrimary`** | `#FFFFFF` | High-contrast pure white for headings, primary labels, and inputs. |
| **`TextSecondary`** | `#9E9EA8` | Muted secondary text, subheadings, and metadata. |
| **`TextTertiary`** | `#686874` | Subdued helper hints, keycap shortcuts, and status timestamps. |
| **`PrimaryBlueHover`** | `#7EC5FF` | Hover state for primary buttons and selected accents. |
| **`PrimaryBluePressed`** | `#3B9FFF` | Pressed state for primary buttons. |
| **`PrimaryBlueBg`** | `#162438` | Tinted azure surface for Recommended badges and selected states. |
| **`InputFocusBg`** | `#1C1C22` | Input background while focused. |
| **`ProgressTrack`** | `#26262E` | Unfilled model download progress track. |
| **`ProgressFill`** | `#5AB4FF` | Filled model download progress bar. |

---

## 3. Typography Hierarchy

### Font Families
- **Display & Interface**: `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Inter", "Ubuntu", sans-serif`
- **Monospace (Hotkeys & Code)**: `"JetBrains Mono", "Ubuntu Mono", "Consolas", monospace`

### Type Scale
| Level | Size | Weight | Tracking | Color | Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Headline Large** | 24–28px | 600 (SemiBold) | `-0.5px` | `#FFFFFF` | Page titles, hero headers |
| **Headline Medium** | 20–22px | 600 (SemiBold) | `-0.4px` | `#FFFFFF` | Section titles, modal headers |
| **Title Large** | 16–18px | 600 (SemiBold) | `-0.3px` | `#FFFFFF` | Card headers, sidebar brand |
| **Body Large** | 14–15px | 400 (Regular) | `0px` | `#FFFFFF` | Primary text, transcripts |
| **Body Medium** | 12–13px | 400 (Regular) | `0px` | `#9E9EA8` | Descriptions, settings labels |
| **Label Small** | 10–11px | 600 (SemiBold) | `+0.8px` | `#686874` | Section eyebrows (uppercase) |
| **Keycap Mono** | 11–12px | 600 (SemiBold) | `0px` | `#5AB4FF` | Shortcut badges |

---

## 4. Component Styles

### Buttons
- **Primary Action**: Electric Azure `#5AB4FF` fill with crisp `#000000` text, 8px radius. Hover brightens to `#7EC5FF`.
- **Secondary / Ghost**: Obsidian card `#18181C` fill with `#26262E` hairline border and `#FFFFFF` text. Hover shifts to `#222228` and border `#3B3B48`.
- **Active Recording**: Deep emerald `#062B1F` fill with `#00E676` border and `#A7F3D0` text.
- **Error / Solutions**: Crimson `#2B0F13` fill with `#FF5252` border and `#FECACA` text.

### Inputs & Selectors
- Background: `#18181C`
- Border: `1px solid #26262E`
- Focused: `1px solid #5AB4FF` with `#1C1C22` background
- Text: `#FFFFFF`
- Placeholder: `#686874`

### Engine & Model Manager
- **Section Cards**: `SurfaceCard` (`#18181C`, 1px `#26262E` border, 12px radius) with a 14px/600 white section title. Sections: Engine, Models, Output, Recording.
- **Engine Choice**: Radio buttons for Groq (cloud) and Offline (local models), followed by one muted hardware recommendation line and quiet fallback/VAD checkboxes.
- **Model Row**: Hairline `#26262E` row with model name, size/notes, one azure `Recommended` badge (`#162438` fill, `#5AB4FF` text and border), a quiet status (Not downloaded, Downloading, Ready, Selected, Download failed, Cancelled) and one action button (Download, Cancel, Select, Delete).
- **Download Progress**: A 6px slim bar (`#26262E` track, `#5AB4FF` fill) inside the downloading row, with the percentage and a Cancel action. Error rows show a quiet red detail line.
- **Onboarding Engine Choice**: Two equal `SurfaceCard` cards with a radio title and one supporting line each: Groq (needs API key) and Offline (download a model). The offline detail step shows the recommended model, size, reason and a model picker.
- **HUD States**: Saved/retry hint uses the existing error capsule with Retry and Solutions; the error state shows the saved retry text only when a saved recording exists. The offline fallback hint and short info hint reuse the existing capsule size, typography and animation. No new bubble colors are introduced.

### Spacing, Radius & Type Tokens
- Spacing follows the 4px grid: `SPACE_XS=4`, `SPACE_SM=8`, `SPACE_MD=12`, `SPACE_LG=16`, `SPACE_XL=20`, `SPACE_XXL=24`.
- Radii: `RADIUS_SM=4`, `RADIUS_MD=8`, `RADIUS_LG=12`, `RADIUS_PILL=16`.
- Type sizes: title 22px, card 16px, section 14px, body 13px, small 12px, micro 11px, badge 10px.

### Voice Orb
- **Idle / Ready**: Electric Azure aura (`#5AB4FF`), inky obsidian core (`#18181C` to `#0E0E12`), glowing cyan-blue mic glyph.
- **Recording**: Active emerald aura (`#00E676`) with harmonic amplitude pulsing and white mic glyph.
- **Transcribing / Polishing**: Vivid violet aura (`#D500F9`) with rhythmic breathing.
- **Error**: Crimson aura (`#FF5252`) with interactive retry pill.

---

## 5. Cross-Platform Parity

FreeFlow maintains identical design tokens, colors, and visual rhythm across:
- **FreeFlow (Desktop)**: Linux (X11 & Wayland), Windows 10/11, macOS
- **FreeFlow Pocket (Android)**: Jetpack Compose Material 3 theme (`Color.kt`, `Theme.kt`, `Type.kt`)

### Desktop Platform Architecture

- `core/platform.py` owns OS detection, standard paths (config, cache, data, log), the display hotkey label and FFmpeg discovery.
- **Hotkeys**: evdev on Linux with pynput fallback; pynput on Windows and macOS. macOS needs Accessibility and Input Monitoring permission.
- **Injection**: Linux keeps Wayland/uinput/X11 paths unchanged; Windows uses clipboard + Win32 Ctrl+V; macOS uses pbcopy + osascript Cmd+V.
- **Recording**: sounddevice (PortAudio) is primary on all platforms. Native fallback is parecord/arecord/ffmpeg on Linux, ffmpeg DirectShow on Windows and ffmpeg AVFoundation on macOS.
- **HUD**: Linux Wayland uses KWin scripts and caption prefix match; Linux X11 uses ToolTip. Windows uses WS_EX_NOACTIVATE tool window, macOS uses a Qt.Tool panel.
- **Offline engine**: automatic install with a standalone Python 3.12 runtime per OS/architecture. Linux Maxwell uses the private Maxwell CTranslate2 runtime; Windows uses stock CTranslate2 with NVIDIA CUDA pip wheels; macOS runs CPU-only because CUDA does not exist there.
- **Packaging**: one PyInstaller spec for all platforms; Linux deb/AppImage, Windows Inno Setup + zip, macOS app + DMG + tarball.

---

## 6. Anti-Slop Design & Spatial Discipline

To ensure a focused, professional utility feel and avoid common AI-generated design slop:

1. **4px Grid Discipline**: All padding, margins, and gaps strictly align to 4px multiples (4px, 8px, 12px, 16px, 20px, 24px).
2. **Single Primary CTA**: Every screen or dialog presents at most one prominent primary action (`#5AB4FF` fill); all auxiliary or dismissive actions use ghost/secondary styling.
3. **No Emoji Clutter**: Action buttons, status labels, and pills use clean typography without emoji markers (e.g., `Retry` instead of `🔁 Retry`, `Dictated` instead of `Injected!`).
4. **Graceful Text Elision**: Any dynamic status string or diagnostic error in compact surfaces (such as the HUD capsule) is metered with font metrics and cleanly elided to prevent layout collisions.
5. **Tactile Keycaps**: Shortcut displays use dedicated `.Keycap` styling with mono typography, subtle boundary hairlines, and restrained bottom elevation.
