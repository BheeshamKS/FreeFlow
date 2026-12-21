"""
FreeFlow Global Hotkey Listener
Provides background system-wide hotkey monitoring across Wayland and X11.
Uses evdev for kernel-level input monitoring with pynput fallback.
Supports both Hold-to-Talk and Toggle recording modes, plus a second
configurable retranscribe hotkey (default Alt+Shift+R).
"""

import asyncio
import logging
import threading
from typing import List, Optional, Set, Tuple

try:
    import evdev
    from evdev import ecodes
except ImportError:
    evdev = None
    ecodes = None

try:
    from pynput import keyboard as pynput_keyboard
except ImportError:
    pynput_keyboard = None

try:
    from PyQt6.QtCore import QThread, pyqtSignal
except ImportError:
    class QThread:
        pass
    def pyqtSignal(*args):
        return None

from core.config import AppConfig
from core.platform import is_linux, is_macos, is_windows

logger = logging.getLogger("FreeFlow.Hotkey")

DEFAULT_RETRANSCRIBE_HOTKEY = "alt+shift+r"

_MODIFIER_ALIASES = {
    "alt": "alt",
    "option": "alt",
    "ctrl": "ctrl",
    "control": "ctrl",
    "shift": "shift",
    "meta": "meta",
    "super": "meta",
    "win": "meta",
    "cmd": "meta",
    "command": "meta",
}
_MODIFIER_ORDER = ["alt", "ctrl", "shift", "meta"]
_MODIFIER_DISPLAY = {"alt": "Alt", "ctrl": "Ctrl", "shift": "Shift", "meta": "Super"}

# Common KDE Plasma / desktop shortcuts that must not be taken by the retry hotkey.
KDE_COMMON_SHORTCUTS = {
    "alt+tab",
    "alt+shift+tab",
    "alt+f1",
    "alt+f2",
    "alt+f4",
    "alt+space",
    "meta+d",
    "meta+l",
    "meta+tab",
    "ctrl+alt+delete",
    "ctrl+alt+l",
}


def resolve_modifier_codes(mod_str: str) -> Set[int]:
    """Map user-friendly modifier string to set of evdev key codes."""
    if not ecodes:
        return set()
    mod = mod_str.upper()
    if "ALT" in mod:
        return {ecodes.KEY_LEFTALT, ecodes.KEY_RIGHTALT}
    elif "CTRL" in mod:
        return {ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL}
    elif "SHIFT" in mod:
        return {ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT}
    elif "META" in mod or "SUPER" in mod:
        return {getattr(ecodes, "KEY_LEFTMETA", 125), getattr(ecodes, "KEY_RIGHTMETA", 126)}
    return set()


def resolve_key_code(key_str: str) -> Optional[int]:
    """Resolve key string (e.g. 'KEY_R', 'KEY_SPACE') to evdev code."""
    if not ecodes:
        return None
    code_name = key_str.upper()
    if not code_name.startswith("KEY_"):
        code_name = f"KEY_{code_name}"
    return getattr(ecodes, code_name, None)


def parse_hotkey_combo(combo: str) -> Tuple[Optional[List[str]], Optional[str]]:
    """Parse a combo like 'alt+shift+r' into (modifier names, key name).

    Returns (None, None) when the combo is empty, has no modifier, or has an
    unknown modifier token.
    """
    tokens = [t.strip().lower() for t in str(combo or "").split("+") if t.strip()]
    if len(tokens) < 2:
        return None, None
    mods: List[str] = []
    for tok in tokens[:-1]:
        name = _MODIFIER_ALIASES.get(tok)
        if name is None:
            return None, None
        if name not in mods:
            mods.append(name)
    key = tokens[-1]
    if key.startswith("key_"):
        key = key[4:]
    if not key:
        return None, None
    mods.sort(key=lambda m: _MODIFIER_ORDER.index(m) if m in _MODIFIER_ORDER else 99)
    return mods, key


def normalize_combo(combo: str) -> str:
    """Return canonical combo text like 'alt+shift+r', or '' when invalid."""
    mods, key = parse_hotkey_combo(combo)
    if mods is None or key is None:
        return ""
    return "+".join(mods + [key])


def format_hotkey_combo(combo: str) -> str:
    """Return display text like 'Alt+Shift+R'."""
    mods, key = parse_hotkey_combo(combo)
    if mods is None or key is None:
        return str(combo or "")
    key_display = key.upper() if len(key) == 1 else key.capitalize()
    return "+".join([_MODIFIER_DISPLAY.get(m, m.capitalize()) for m in mods] + [key_display])


def _modifier_name_from_code(code: str) -> str:
    up = str(code or "").upper()
    if "ALT" in up:
        return "alt"
    if "CTRL" in up:
        return "ctrl"
    if "SHIFT" in up:
        return "shift"
    if "META" in up or "SUPER" in up:
        return "meta"
    return ""


def _key_name_from_code(code: str) -> str:
    return str(code or "").upper().replace("KEY_", "").lower()


def main_hotkey_combo(config: AppConfig) -> str:
    """Return canonical combo text for the main recording hotkey."""
    mod = _modifier_name_from_code(getattr(config, "hotkey_modifier", ""))
    key = _key_name_from_code(getattr(config, "hotkey_key", ""))
    return "+".join([p for p in (mod, key) if p])


def validate_retranscribe_hotkey(config: AppConfig) -> Tuple[bool, str]:
    """Check the retranscribe hotkey against the main hotkey and common KDE shortcuts.

    Returns (ok, reason). Reason is empty when ok.
    """
    combo = getattr(config, "retranscribe_hotkey", DEFAULT_RETRANSCRIBE_HOTKEY) or DEFAULT_RETRANSCRIBE_HOTKEY
    mods, key = parse_hotkey_combo(combo)
    if mods is None or key is None:
        return False, f"'{combo}' needs a modifier and a key"
    norm = "+".join(mods + [key])
    if norm == main_hotkey_combo(config):
        return False, f"'{format_hotkey_combo(combo)}' conflicts with the main recording hotkey"
    if norm in KDE_COMMON_SHORTCUTS:
        return False, f"'{format_hotkey_combo(combo)}' clashes with a common desktop shortcut"
    return True, ""


def _pynput_modifier_held(current_keys, mod_name: str) -> bool:
    """Return True when a modifier is held in a pynput key set."""
    if pynput_keyboard is None:
        return False
    Key = pynput_keyboard.Key
    if mod_name == "alt":
        names = ["alt", "alt_l", "alt_r", "alt_gr"]
    elif mod_name == "ctrl":
        names = ["ctrl", "ctrl_l", "ctrl_r"]
    elif mod_name == "shift":
        names = ["shift", "shift_l", "shift_r"]
    elif mod_name == "meta":
        names = ["cmd", "cmd_l", "cmd_r"]
    else:
        return False
    candidates = [getattr(Key, n, None) for n in names]
    return any(k in current_keys for k in candidates if k is not None)


def _pynput_key_name(key) -> str:
    """Return the canonical key name for a pynput key event."""
    try:
        ch = getattr(key, "char", None)
        if ch and len(ch) == 1:
            return ch.lower()
        name = getattr(key, "name", None)
        if name:
            return str(name).lower()
    except Exception:
        pass
    return ""


def _pynput_key_matches(key, key_name: str) -> bool:
    """Return True when a pynput key event matches a canonical key name."""
    if pynput_keyboard is None:
        return False
    target = str(key_name or "").upper().replace("KEY_", "").lower()
    if not target:
        return False
    try:
        if hasattr(key, "char") and key.char and key.char.lower() == target:
            return True
        if target == "space" and key == pynput_keyboard.Key.space:
            return True
        if hasattr(pynput_keyboard.Key, target):
            return key == getattr(pynput_keyboard.Key, target)
    except Exception:
        pass
    return False


class HotkeyListener(QThread):
    """
    Background worker thread monitoring global input events for trigger combinations.
    Emits start_recording and stop_recording signals based on toggle or hold logic,
    and retranscribe_requested for the second retranscribe hotkey.
    """

    start_recording = pyqtSignal() if QThread is not None else None
    stop_recording = pyqtSignal() if QThread is not None else None
    retranscribe_requested = pyqtSignal() if QThread is not None else None
    error_occurred = pyqtSignal(str) if QThread is not None else None

    def __init__(self, config: AppConfig):
        super().__init__()
        self.config = config
        self._running = False
        self._is_active_recording = False

        # State tracking
        self._modifier_held = False
        self._key_held = False
        self._pressed_keys: Set[int] = set()
        self._pressed_modifiers: Set[str] = set()
        self._retranscribe_key_active = False

        # Retranscribe hotkey state
        self.retranscribe_enabled = False
        self.retranscribe_combo = ""
        self.retranscribe_modifiers: List[str] = []
        self.retranscribe_key = ""
        self.retranscribe_status = ""
        self._retranscribe_key_code: Optional[int] = None
        self._refresh_retranscribe_hotkey()

        # evdev async loop handle
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._pynput_listener: Optional[pynput_keyboard.Listener] = None

    def _refresh_retranscribe_hotkey(self):
        """Validate and cache the retranscribe hotkey combo."""
        combo = getattr(self.config, "retranscribe_hotkey", DEFAULT_RETRANSCRIBE_HOTKEY) or DEFAULT_RETRANSCRIBE_HOTKEY
        ok, reason = validate_retranscribe_hotkey(self.config)
        self.retranscribe_status = reason
        if not ok:
            self.retranscribe_enabled = False
            self.retranscribe_combo = ""
            self.retranscribe_modifiers = []
            self.retranscribe_key = ""
            self._retranscribe_key_code = None
            logger.warning(f"Retranscribe hotkey refused: {reason}")
            return
        mods, key = parse_hotkey_combo(combo)
        self.retranscribe_enabled = True
        self.retranscribe_modifiers = list(mods or [])
        self.retranscribe_key = key or ""
        self.retranscribe_combo = "+".join(self.retranscribe_modifiers + [self.retranscribe_key])
        self._retranscribe_key_code = resolve_key_code(self.retranscribe_key)
        logger.info(f"Retranscribe hotkey registered: {format_hotkey_combo(combo)}")

    def get_retranscribe_display_hotkey(self) -> str:
        """Return display text for the active retranscribe hotkey."""
        if not self.retranscribe_enabled:
            return ""
        return format_hotkey_combo(self.retranscribe_combo)

    def update_config(self, new_config: AppConfig):
        """Update hotkey configuration."""
        self.config = new_config
        self._refresh_retranscribe_hotkey()
        logger.info(f"Updated hotkey config: {self.config.get_display_hotkey()} (Mode: {self.config.hotkey_mode})")

    def run(self):
        """Thread entrypoint."""
        self._running = True
        logger.info(f"Starting Hotkey listener for '{self.config.get_display_hotkey()}' (mode={self.config.hotkey_mode})")
        if self.retranscribe_enabled:
            logger.info(f"Retranscribe hotkey active: {self.get_retranscribe_display_hotkey()}")

        # On Linux, try evdev first (Wayland & X11 kernel-level monitoring)
        evdev_success = False
        if is_linux() and evdev is not None:
            try:
                evdev_success = self._run_evdev()
            except PermissionError:
                logger.warning("Permission denied accessing /dev/input/*. Ensure user is in 'input' group.")
            except Exception as e:
                logger.warning(f"evdev listener failed to initialize: {e}")

        # On Windows, macOS, or Linux without evdev: use pynput
        if not evdev_success and self._running:
            logger.info("Starting pynput global keyboard listener...")
            if pynput_keyboard is not None:
                try:
                    self._run_pynput()
                except Exception as e:
                    if is_macos():
                        err = f"macOS Accessibility permission required: System Settings -> Privacy & Security -> Accessibility ({e})"
                    else:
                        err = f"Failed to start keyboard hook: {e}"
                    logger.error(err)
                    if self.error_occurred:
                        self.error_occurred.emit(err)
            else:
                if is_linux():
                    err = "No functional keyboard listener could be started. Please check /dev/input permissions."
                else:
                    err = "pynput is not installed. Please install requirements: pip install pynput"
                logger.error(err)
                if self.error_occurred:
                    self.error_occurred.emit(err)

    def _find_keyboards(self) -> List["evdev.InputDevice"]:
        """Discover all connected hardware keyboards via evdev."""
        keyboards = []
        try:
            device_paths = evdev.list_devices()
        except Exception as e:
            logger.debug(f"list_devices error: {e}")
            return []

        for path in device_paths:
            try:
                dev = evdev.InputDevice(path)
                caps = dev.capabilities()
                if ecodes.EV_KEY in caps:
                    keys = caps[ecodes.EV_KEY]
                    # Check if device has standard letter keys like KEY_A or KEY_SPACE
                    if ecodes.KEY_A in keys and ecodes.KEY_SPACE in keys:
                        keyboards.append(dev)
                        logger.debug(f"Found input keyboard: {dev.name} ({dev.path})")
            except Exception:
                continue
        return keyboards

    def _run_evdev(self) -> bool:
        """Run asynchronous evdev event loop across all keyboards."""
        keyboards = self._find_keyboards()
        if not keyboards:
            logger.debug("No evdev keyboard devices found accessible to this user.")
            return False

        logger.info(f"Listening on {len(keyboards)} keyboard device(s) via evdev.")
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        async def listen_all():
            tasks = [self._handle_device(dev) for dev in keyboards]
            await asyncio.gather(*tasks, return_exceptions=True)

        try:
            self._loop.run_until_complete(listen_all())
            return True
        except asyncio.CancelledError:
            return True
        finally:
            if self._loop and not self._loop.is_closed():
                self._loop.close()

    def _update_modifier_state(self, code: int, is_press: bool):
        """Track held modifiers by canonical name for combo matching."""
        for name in ("alt", "ctrl", "shift", "meta"):
            if code in resolve_modifier_codes(name.upper()):
                if is_press:
                    self._pressed_modifiers.add(name)
                else:
                    self._pressed_modifiers.discard(name)
                return

    def _retranscribe_mod_ok(self, held_modifiers: Optional[Set[str]] = None) -> bool:
        held = self._pressed_modifiers if held_modifiers is None else held_modifiers
        return all(m in held for m in self.retranscribe_modifiers)

    def _maybe_emit_retranscribe(self, key_name: str, is_press: bool, held_modifiers: Optional[Set[str]] = None) -> bool:
        """Emit retranscribe_requested when the combo matches. Returns True if handled."""
        if not self.retranscribe_enabled or not is_press:
            return False
        if not key_name or key_name.lower() != self.retranscribe_key:
            return False
        if not self._retranscribe_mod_ok(held_modifiers):
            return False
        logger.info("Hotkey RETRANSCRIBE -> retranscribe_requested")
        if self.retranscribe_requested:
            self.retranscribe_requested.emit()
        return True

    async def _handle_device(self, dev: "evdev.InputDevice"):
        """Process input events from an individual keyboard."""
        mod_codes = resolve_modifier_codes(self.config.hotkey_modifier)
        trigger_code = resolve_key_code(self.config.hotkey_key)

        try:
            async for event in dev.async_read_loop():
                if not self._running:
                    break

                if event.type != ecodes.EV_KEY:
                    continue

                # event.value: 0 = up, 1 = down, 2 = autorepeat
                if event.value == 2:
                    continue  # Ignore autorepeat

                is_press = (event.value == 1)
                if is_press:
                    self._pressed_keys.add(event.code)
                else:
                    self._pressed_keys.discard(event.code)
                self._update_modifier_state(event.code, is_press)

                # Re-evaluate codes in case config changed
                mod_codes = resolve_modifier_codes(self.config.hotkey_modifier)
                trigger_code = resolve_key_code(self.config.hotkey_key)

                # Retranscribe combo first so it never triggers the main hotkey
                if self.retranscribe_enabled and event.code == self._retranscribe_key_code:
                    if is_press:
                        if self._maybe_emit_retranscribe(self.retranscribe_key, True, self._pressed_modifiers):
                            self._retranscribe_key_active = True
                            continue
                    elif self._retranscribe_key_active:
                        self._retranscribe_key_active = False
                        continue

                if mod_codes and event.code in mod_codes:
                    self._modifier_held = is_press

                elif event.code == trigger_code:
                    self._key_held = is_press
                    self._on_trigger_event(is_press)

        except (OSError, asyncio.CancelledError):
            pass
        finally:
            dev.close()

    def _on_trigger_event(self, key_down: bool):
        """Evaluate state machine transitions for Toggle and Hold modes."""
        has_mod = bool(self.config.hotkey_modifier)
        mod_ok = (not has_mod) or self._modifier_held

        if self.config.hotkey_mode == "toggle":
            # Toggle Mode: Triggered on fresh press while modifier is satisfied
            if key_down and mod_ok:
                if not self._is_active_recording:
                    self._is_active_recording = True
                    logger.info("Hotkey TOGGLE -> START Recording")
                    if self.start_recording:
                        self.start_recording.emit()
                else:
                    self._is_active_recording = False
                    logger.info("Hotkey TOGGLE -> STOP Recording")
                    if self.stop_recording:
                        self.stop_recording.emit()

        elif self.config.hotkey_mode == "hold":
            # Hold-to-Talk Mode
            if key_down and mod_ok:
                if not self._is_active_recording:
                    self._is_active_recording = True
                    logger.info("Hotkey HOLD -> START Recording")
                    if self.start_recording:
                        self.start_recording.emit()
            elif not key_down:
                if self._is_active_recording:
                    self._is_active_recording = False
                    logger.info("Hotkey HOLD -> STOP Recording (Key Released)")
                    if self.stop_recording:
                        self.stop_recording.emit()

    def _run_pynput(self):
        """Fallback pynput global keyboard listener (for X11 / standard desktop)."""
        current_keys = set()

        def on_press(key):
            if not self._running:
                return False
            current_keys.add(key)
            self._check_pynput_combo(current_keys, is_press=True, key=key)

        def on_release(key):
            if not self._running:
                return False
            current_keys.discard(key)
            self._check_pynput_combo(current_keys, is_press=False, key=key)

        with pynput_keyboard.Listener(on_press=on_press, on_release=on_release) as listener:
            self._pynput_listener = listener
            listener.join()

    def _check_pynput_combo(self, current_keys, is_press: bool, key):
        """Evaluate pynput key combinations."""
        # Retranscribe combo first so it never triggers the main hotkey
        if is_press and self.retranscribe_enabled:
            held = {m for m in ("alt", "ctrl", "shift", "meta") if _pynput_modifier_held(current_keys, m)}
            if self._maybe_emit_retranscribe(_pynput_key_name(key), True, held):
                return

        mod = self.config.hotkey_modifier.upper()
        target_key_char = self.config.hotkey_key.upper().replace("KEY_", "").lower()

        # Check modifier
        mod_held = True
        if "ALT" in mod or "OPTION" in mod:
            mod_held = _pynput_modifier_held(current_keys, "alt")
        elif "CTRL" in mod:
            mod_held = _pynput_modifier_held(current_keys, "ctrl")
        elif "SHIFT" in mod:
            mod_held = _pynput_modifier_held(current_keys, "shift")
        elif "CMD" in mod or "COMMAND" in mod or "META" in mod or "SUPER" in mod or "WIN" in mod:
            mod_held = _pynput_modifier_held(current_keys, "meta")

        # Check target key
        is_target = _pynput_key_matches(key, target_key_char)

        if is_target:
            self._modifier_held = mod_held
            self._on_trigger_event(is_press)

    def trigger_toggle_manual(self):
        """Allows UI (e.g. tray menu or button) to manually trigger recording toggle."""
        if not self._is_active_recording:
            self._is_active_recording = True
            if self.start_recording:
                self.start_recording.emit()
        else:
            self._is_active_recording = False
            if self.stop_recording:
                self.stop_recording.emit()

    def stop(self):
        """Safely terminate listener thread and loops."""
        self._running = False
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._pynput_listener:
            try:
                self._pynput_listener.stop()
            except Exception:
                pass
        self.quit()
