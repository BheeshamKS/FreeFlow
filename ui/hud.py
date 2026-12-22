"""
FreeFlow Floating HUD — Human-Crafted Wispr Flow Interface
Features an ambient floating glass capsule, interactive dragging,
multi-layered breathing voice orb, harmonic audio visualizer, and reliable
always-on-top rendering across Linux X11 and Wayland desktops.
"""

import math
import os
import random
import shutil
import subprocess
import tempfile
import time
from typing import List, Optional


def is_wayland_session() -> bool:
    """Return True when running under a Wayland compositor session."""
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    return "wayland" in session or bool(os.environ.get("WAYLAND_DISPLAY"))


def is_kde_wayland_session() -> bool:
    """Return True when running on KDE Plasma with KWin and Wayland."""
    if not is_wayland_session():
        return False
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    return "KDE" in desktop or bool(os.environ.get("KDE_FULL_SESSION"))


HUD_CAPTION_PREFIX = "FreeFlow HUD"

# Short HUD messages for saved recordings and offline fallback.
DEFAULT_SAVED_MESSAGE = "Saved. Alt+Shift+R to retry"
DEFAULT_NO_RECORDING_MESSAGE = "No saved recording to retry"
DEFAULT_FALLBACK_MESSAGE = "Using offline model"


def _recording_store_text(helper_name: str, fallback: str) -> str:
    """Read a short HUD message from core.recording_store when available."""
    try:
        from core import recording_store  # type: ignore
        helper = getattr(recording_store, helper_name, None)
        if callable(helper):
            value = helper()
            if isinstance(value, str) and value.strip():
                return value.strip()
    except Exception:
        pass
    return fallback


def saved_retry_message() -> str:
    return _recording_store_text("saved_retry_message", DEFAULT_SAVED_MESSAGE)


def no_recording_message() -> str:
    return _recording_store_text("no_recording_message", DEFAULT_NO_RECORDING_MESSAGE)


def has_saved_recording() -> bool:
    """Return True when core.recording_store reports a saved recording."""
    try:
        from core import recording_store  # type: ignore
        return bool(recording_store.has_recording())
    except Exception:
        return False


def is_hud_caption(caption: str) -> bool:
    """Return True if a window caption belongs to the floating HUD capsule.

    Qt appends the application display name on KWin Wayland, so the real
    caption is "FreeFlow HUD — FreeFlow". Match the prefix only, and never
    match the Hub window ("FreeFlow").
    """
    return isinstance(caption, str) and caption.startswith(HUD_CAPTION_PREFIX)


# One-shot KWin script that moves the HUD capsule to the bottom center.
# On Wayland, clients cannot position their own windows; KWin scripting can.
KWIN_HUD_MONITOR_PLUGIN = "freeflow_hud_monitor"

# Persistent KWin script: moves the HUD to the bottom and keeps keyboard focus on
# the user's previous window (Wayland top-level windows gain focus on map).
KWIN_HUD_MONITOR_SCRIPT = """
var ffLastActive = null;
function ffIsHud(w) {
  try { return !!w && typeof w.caption === "string" && w.caption.indexOf("FreeFlow HUD") === 0; } catch (err) { return false; }
}
function ffPlaceHud(w) {
  try {
    if (!ffIsHud(w)) { return; }
    var area = workspace.clientArea(KWin.MaximizeArea, w);
    if (area && area.width > 0 && area.height > 0) {
      var x = area.x + Math.round((area.width - w.width) / 2);
      var y = area.y + area.height - w.height - 70;
      w.frameGeometry = { x: x, y: y, width: w.width, height: w.height };
    }
    w.keepAbove = true;
    w.skipTaskbar = true;
    w.skipSwitcher = true;
  } catch (err) {}
}
function ffRestoreFocus() {
  try {
    if (!ffLastActive) { return; }
    var wins = workspace.windowList();
    for (var i = 0; i < wins.length; i++) {
      if (wins[i] === ffLastActive) {
        workspace.activeWindow = ffLastActive;
        return;
      }
    }
  } catch (err) {}
}
workspace.windowAdded.connect(function (w) {
  if (ffIsHud(w)) {
    ffPlaceHud(w);
    ffRestoreFocus();
  }
});
workspace.windowActivated.connect(function (w) {
  if (ffIsHud(w)) {
    ffPlaceHud(w);
    ffRestoreFocus();
  } else if (w) {
    ffLastActive = w;
  }
});
(function () {
  var wins = workspace.windowList();
  for (var i = 0; i < wins.length; i++) {
    if (ffIsHud(wins[i])) { ffPlaceHud(wins[i]); }
  }
})();
"""

KWIN_HUD_POSITION_SCRIPT = """
(function () {
  try {
    var list = workspace.windowList();
    for (var i = 0; i < list.length; i++) {
      var w = list[i];
      if (w.caption && typeof w.caption === "string" && w.caption.indexOf("FreeFlow HUD") === 0) {
        var area = workspace.clientArea(KWin.MaximizeArea, w);
        if (area && area.width > 0 && area.height > 0) {
          var x = area.x + Math.round((area.width - w.width) / 2);
          var y = area.y + area.height - w.height - 70;
          w.frameGeometry = { x: x, y: y, width: w.width, height: w.height };
          w.keepAbove = true;
        }
      }
    }
  } catch (err) {}
})();
"""

try:
    from PyQt6.QtCore import Qt, QTimer, QPoint, QPointF, QRectF, pyqtSignal
    from PyQt6.QtGui import (
        QPainter, QColor, QPen, QBrush, QFont,
        QLinearGradient, QRadialGradient, QMouseEvent
    )
    from PyQt6.QtWidgets import QWidget, QApplication
except ImportError:
    class QWidget:
        pass
    def pyqtSignal(*args):
        return None


class RecordingHUD(QWidget):
    """
    Floating desktop capsule HUD.
    Renders cleanly above all windows (browsers, IDEs, terminals) without stealing focus.
    Draggable by clicking and moving anywhere on the capsule.
    """

    solutions_requested = pyqtSignal(str)
    retry_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)

        # Window Flags per platform (Linux paths stay exactly as released):
        # Linux Wayland: frameless top-level without focus (KWin positions it).
        # Linux X11: ToolTip + Frameless + StaysOnTop floats above all apps.
        # Windows: frameless tool window, topmost, no activation, hidden from taskbar.
        # macOS: Qt.Tool maps to an NSPanel that floats above full-screen apps.
        from core.platform import is_windows, is_macos

        self._is_windows_hud = is_windows()
        self._is_macos_hud = is_macos()
        flags = (
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint
        )
        if self._is_windows_hud:
            flags |= (
                Qt.WindowType.Tool |
                Qt.WindowType.WindowDoesNotAcceptFocus
            )
        elif self._is_macos_hud:
            flags |= (
                Qt.WindowType.Tool |
                Qt.WindowType.WindowDoesNotAcceptFocus
            )
        elif is_wayland_session():
            flags |= Qt.WindowType.WindowDoesNotAcceptFocus
        else:
            flags |= Qt.WindowType.ToolTip
        self.setWindowFlags(flags)

        # Stable caption so KWin scripting can find and move the capsule on Wayland
        self.setWindowTitle("FreeFlow HUD")

        # Translucent background & no focus stealing
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if self._is_windows_hud:
            self._apply_windows_no_activate()

        self.setFixedSize(420, 58)

        # Error-state action button geometry (shared by paint and hit-testing)
        self._retry_rect = QRectF(self.width() - 182.0, 16.0, 72.0, 26.0)
        self._solutions_rect = QRectF(self.width() - 104.0, 16.0, 92.0, 26.0)
        self._solutions_only_rect = QRectF(self.width() - 114.0, 16.0, 100.0, 26.0)

        # State management
        self.state = "hidden"
        self.status_message = "Listening..."
        self._current_audio_level = 0.0
        self._record_start_time = 0.0
        self._last_error_details = ""
        self.recovery_available = False

        # Dragging support
        self._drag_pos: Optional[QPoint] = None

        # Waveform animation
        self._phase = 0.0
        self.num_bars = 9
        self.bar_heights: List[float] = [7.0] * self.num_bars

        # 30 FPS render animation loop
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._update_animation)

        # Auto-hide timer for finished states
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.hide_hud)

        # On KDE Wayland, install a KWin script that positions the bubble at the
        # bottom and returns keyboard focus to the user's previous window.
        # Skip this in headless test runs so tests never touch the live KWin session.
        if is_kde_wayland_session() and os.environ.get("QT_QPA_PLATFORM", "") != "offscreen":
            self._load_kwin_monitor()

    def _apply_windows_no_activate(self):
        """Expose WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW so the HUD never steals focus."""
        try:
            import ctypes
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_TOPMOST = 0x00000008
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE,
                style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST,
            )
            user32.SetWindowPos(
                hwnd, -1, 0, 0, 0, 0,
                0x0001 | 0x0002 | 0x0010,  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
            )
        except Exception:
            pass

    def snap_to_screen(self):
        """Center the HUD capsule above the bottom dock/taskbar."""
        screen = QApplication.primaryScreen()
        if screen:
            geom = screen.availableGeometry()
            x = int(geom.center().x() - (self.width() / 2))
            # 70px above bottom to ensure clearance over docks/taskbars
            y = int(geom.bottom() - self.height() - 70)
            self.move(x, y)

    def _load_kwin_monitor(self):
        """Load the persistent KWin monitor script once per app run (KDE Wayland)."""
        try:
            qdbus = shutil.which("qdbus6") or shutil.which("qdbus")
            if not qdbus:
                return
            script_path = os.path.join(tempfile.gettempdir(), "freeflow_hud_monitor.js")
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(KWIN_HUD_MONITOR_SCRIPT)
            subprocess.run(
                [qdbus, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", KWIN_HUD_MONITOR_PLUGIN],
                capture_output=True, timeout=1.0
            )
            # Give KWin time to finish unloading any previous copy.
            time.sleep(0.25)
            res = subprocess.run(
                [qdbus, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", script_path, KWIN_HUD_MONITOR_PLUGIN],
                capture_output=True, text=True, timeout=1.0
            )
            script_id = res.stdout.strip()
            if not script_id.isdigit():
                return
            subprocess.run(
                [qdbus, "org.kde.KWin", f"/Scripting/Script{script_id}", "org.kde.kwin.Script.run"],
                capture_output=True, timeout=1.0
            )
        except Exception:
            pass

    def _move_via_kwin(self):
        """Move the HUD to the bottom center via KWin D-Bus scripting (KDE Wayland)."""
        try:
            qdbus = shutil.which("qdbus6") or shutil.which("qdbus")
            if not qdbus:
                return
            script_path = os.path.join(
                tempfile.gettempdir(), f"freeflow_hud_position_{os.getpid()}.js"
            )
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(KWIN_HUD_POSITION_SCRIPT)
            # Unique plugin name each time so KWin never reuses an unloaded script.
            plugin_name = f"freeflow_hud_position_{os.getpid()}_{time.monotonic_ns()}"
            res = subprocess.run(
                [qdbus, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", script_path, plugin_name],
                capture_output=True, text=True, timeout=1.0
            )
            script_id = res.stdout.strip()
            if not script_id.isdigit():
                return
            subprocess.run(
                [qdbus, "org.kde.KWin", f"/Scripting/Script{script_id}", "org.kde.kwin.Script.run"],
                capture_output=True, timeout=1.0
            )
            subprocess.run(
                [qdbus, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", plugin_name],
                capture_output=True, timeout=1.0
            )
        except Exception:
            pass

    def _present(self):
        """Show and raise the HUD, then place it at the bottom on KDE Wayland."""
        if getattr(self, "_is_windows_hud", False):
            self._apply_windows_no_activate()
        self.show()
        self.raise_()
        if getattr(self, "_is_macos_hud", False):
            # Qt.Tool panels can drop below full-screen apps without re-raising.
            QTimer.singleShot(80, self.raise_)
        if is_kde_wayland_session():
            # KWin maps the window asynchronously, so retry until it exists.
            for delay in (60, 150, 350, 700):
                QTimer.singleShot(delay, self._move_via_kwin)

    def set_error(
        self,
        message: Optional[str] = None,
        error_details: str = "",
        recovery_available: bool = False
    ):
        """Helper to transition HUD directly to error state with diagnostic info and retry affordance."""
        self._last_error_details = error_details
        self.recovery_available = recovery_available
        self.set_state("error", message=message)

    def set_saved(self, message: Optional[str] = None, error_details: str = ""):
        """Show the saved-recording retry hint with Retry and Solutions actions."""
        self._last_error_details = error_details
        self.recovery_available = True
        self.set_state("saved", message=message or saved_retry_message())

    def set_fallback_hint(self, message: Optional[str] = None):
        """Show a short hint that transcription is running on the offline model."""
        self.set_state("fallback", message=message or DEFAULT_FALLBACK_MESSAGE)

    def set_hint(self, message: Optional[str] = None):
        """Show a short informational hint (for example, no saved recording)."""
        self.set_state("hint", message=message or no_recording_message())

    def set_state(self, new_state: str, message: Optional[str] = None):
        """Transition HUD state and force immediate top-level presentation."""
        self.state = new_state
        self.hide_timer.stop()

        if new_state == "recording":
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.status_message = message or "Listening..."
            self._record_start_time = time.time()
            self.snap_to_screen()
            self._present()
            if not self.anim_timer.isActive():
                self.anim_timer.start(33)

        elif new_state == "transcribing":
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.status_message = message or "Transcribing..."
            if not self.isVisible():
                self.snap_to_screen()
            self._present()
            if not self.anim_timer.isActive():
                self.anim_timer.start(33)

        elif new_state == "formatting":
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.status_message = message or "Polishing with AI..."
            if not self.isVisible():
                self.snap_to_screen()
            self._present()
            if not self.anim_timer.isActive():
                self.anim_timer.start(33)

        elif new_state == "done":
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.status_message = message or "Dictated"
            self.anim_timer.stop()
            if not self.isVisible():
                self.snap_to_screen()
            self._present()
            self.update()
            self.hide_timer.start(1800)

        elif new_state == "error":
            # Change cursor to hand to show clickability for solutions
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            if message:
                self.status_message = message
            elif has_saved_recording():
                self.status_message = saved_retry_message()
            else:
                self.status_message = "Transcription failed"
            self.anim_timer.stop()
            if not self.isVisible():
                self.snap_to_screen()
            self._present()
            self.update()
            # Give user 8 seconds to click for solutions before auto-dismissing
            self.hide_timer.start(8000)

        elif new_state == "saved":
            # Saved recording retry hint: same capsule and actions as error
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.status_message = message or saved_retry_message()
            self.recovery_available = True
            self.anim_timer.stop()
            if not self.isVisible():
                self.snap_to_screen()
            self._present()
            self.update()
            self.hide_timer.start(8000)

        elif new_state == "fallback":
            # Offline model hint: same animated capsule as transcribing
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.status_message = message or DEFAULT_FALLBACK_MESSAGE
            if not self.isVisible():
                self.snap_to_screen()
            self._present()
            if not self.anim_timer.isActive():
                self.anim_timer.start(33)

        elif new_state == "hint":
            # Short informational hint, same capsule as done
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.status_message = message or no_recording_message()
            self.anim_timer.stop()
            if not self.isVisible():
                self.snap_to_screen()
            self._present()
            self.update()
            self.hide_timer.start(3000)

        elif new_state == "hidden":
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.hide_hud()

    def update_audio_level(self, level: float):
        """Update live voice volume (0.0 to 1.0)."""
        self._current_audio_level = max(0.0, min(1.0, level))

    def _update_animation(self):
        """Animate visualizer with harmonic wave math and live microphone level."""
        self._phase += 0.24

        if self.state == "recording":
            for i in range(self.num_bars):
                harmonic = math.sin(self._phase + (i * 0.75))
                base = 6.0
                voice_boost = self._current_audio_level * 36.0 * (0.6 + 0.4 * abs(harmonic))
                target = base + voice_boost + random.uniform(0.0, 3.0)
                self.bar_heights[i] += (target - self.bar_heights[i]) * 0.45

        elif self.state in ("transcribing", "formatting", "fallback"):
            for i in range(self.num_bars):
                target = 6.0 + abs(math.sin(self._phase + (i * 0.65))) * 18.0
                self.bar_heights[i] += (target - self.bar_heights[i]) * 0.35

        self.update()

    def hide_hud(self):
        self.state = "hidden"
        self.anim_timer.stop()
        self.hide()

    # --------------------------------------------------------------------------
    # Interactive Dragging Support
    # --------------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent):
        if self.state in ("error", "saved"):
            pos = event.position()
            if self.recovery_available:
                if self._retry_rect.contains(pos):
                    if self.retry_requested:
                        self.retry_requested.emit()
                    event.accept()
                    return

            # Clicking solutions or elsewhere on error capsule opens troubleshooting dialog
            if self.solutions_requested:
                self.solutions_requested.emit(self._last_error_details)
            self.hide_hud()
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent):
        if event.buttons() == Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._drag_pos = None

    # --------------------------------------------------------------------------
    # Painting
    # --------------------------------------------------------------------------
    def paintEvent(self, event):
        if self.state == "hidden":
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)

        # 1. Dark Frosted Obsidian Capsule Container
        bg_gradient = QLinearGradient(0, 0, 0, self.height())
        bg_gradient.setColorAt(0.0, QColor(14, 14, 18, 250))  # DarkSurface (#0E0E12)
        bg_gradient.setColorAt(1.0, QColor(0, 0, 0, 252))    # DarkBackground (#000000)

        # Quiet hairline border (#26262E), accented with subtle red on error
        if self.state in ("error", "saved"):
            border_color = QColor(255, 82, 82, 130)   # Subtle AccentRed (#FF5252)
        else:
            border_color = QColor(38, 38, 46, 230)    # DarkCardBorder (#26262E)

        painter.setBrush(QBrush(bg_gradient))
        painter.setPen(QPen(border_color, 1.0))
        painter.drawRoundedRect(rect, 27.0, 27.0)

        # 2. Glowing Voice Orb (Wispr style multi-layer radial gradient)
        orb_center = QPointF(28.0, float(self.height() / 2.0))
        pulse = (math.sin(self._phase * 2.2) + 1.0) / 2.0

        if self.state == "recording":
            glow_radius = 18.0 + (pulse * 5.0) + (self._current_audio_level * 8.0)
            orb_radius = 7.5 + (pulse * 2.0) + (self._current_audio_level * 5.0)

            # Outer diffuse aura
            aura = QRadialGradient(orb_center, glow_radius)
            aura.setColorAt(0.0, QColor(0, 230, 118, int(100 + 70 * pulse)))
            aura.setColorAt(0.6, QColor(90, 180, 255, int(40 * pulse)))
            aura.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(QBrush(aura))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(orb_center, glow_radius, glow_radius)

            # Core
            core = QRadialGradient(orb_center, orb_radius)
            core.setColorAt(0.0, QColor(255, 255, 255))
            core.setColorAt(0.5, QColor(0, 230, 118))
            core.setColorAt(1.0, QColor(0, 170, 85))
            painter.setBrush(QBrush(core))
            painter.drawEllipse(orb_center, orb_radius, orb_radius)

        elif self.state in ("transcribing", "formatting", "fallback"):
            aura = QRadialGradient(orb_center, 18.0)
            aura.setColorAt(0.0, QColor(213, 0, 249, 130))
            aura.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(QBrush(aura))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(orb_center, 18.0, 18.0)

            painter.setBrush(QBrush(QColor(213, 0, 249)))
            painter.drawEllipse(orb_center, 6.5, 6.5)

        elif self.state in ("done", "hint"):
            painter.setBrush(QBrush(QColor(90, 180, 255)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(orb_center, 6.0, 6.0)

        else:
            painter.setBrush(QBrush(QColor(255, 82, 82)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(orb_center, 6.0, 6.0)

        # 3. Typography & Duration Timer
        painter.setPen(QColor(241, 245, 249))
        font_main = QFont("Inter, Ubuntu, Cantarell, Sans-Serif", 10, QFont.Weight.DemiBold)
        painter.setFont(font_main)

        if self.state in ("error", "saved"):
            # Confine error text so it doesn't collide with action pills, and use clean elision
            buttons_left = self._retry_rect.left() if self.recovery_available else self._solutions_only_rect.left()
            avail_w = max(40, int(buttons_left - 10 - 48))
            metrics = painter.fontMetrics()
            elided = metrics.elidedText(self.status_message, Qt.TextElideMode.ElideRight, avail_w)
            text_rect = QRectF(48, 12, float(avail_w), 34)
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                elided
            )
        elif self.state in ("hint", "fallback"):
            metrics = painter.fontMetrics()
            right_reserve = 108 if self.state == "fallback" else 24
            avail_w = max(40, self.width() - 48 - right_reserve)
            elided = metrics.elidedText(self.status_message, Qt.TextElideMode.ElideRight, avail_w)
            painter.drawText(
                QRectF(48, 12, float(avail_w), 34),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                elided
            )
        else:
            painter.drawText(48, 34, self.status_message)

        if self.state == "recording" and self._record_start_time > 0:
            elapsed = int(time.time() - self._record_start_time)
            mins, secs = divmod(elapsed, 60)
            painter.setPen(QColor(148, 163, 184))
            font_timer = QFont("JetBrains Mono, Ubuntu Mono, monospace", 9, QFont.Weight.Normal)
            painter.setFont(font_timer)
            painter.drawText(136, 34, f"{mins}:{secs:02d}")

        # 4. Harmonic Audio Waveform Bars (Right Side)
        if self.state in ("recording", "transcribing", "formatting", "fallback"):
            bar_width = 3.2
            bar_spacing = 4.0
            total_bars_width = (self.num_bars * bar_width) + ((self.num_bars - 1) * bar_spacing)
            start_x = self.width() - 24.0 - total_bars_width
            center_y = float(self.height() / 2.0)

            for i, h in enumerate(self.bar_heights):
                x = start_x + (i * (bar_width + bar_spacing))
                clamped_h = max(4.0, min(34.0, h))
                y = center_y - (clamped_h / 2.0)

                bar_grad = QLinearGradient(x, y, x, y + clamped_h)
                if self.state == "recording":
                    bar_grad.setColorAt(0.0, QColor(50, 255, 228, 255))  # Electric Cyan (#32FFE4)
                    bar_grad.setColorAt(1.0, QColor(90, 180, 255, 235))  # Primary Blue (#5AB4FF)
                else:
                    bar_grad.setColorAt(0.0, QColor(213, 0, 249, 240))   # Accent Violet (#D500F9)
                    bar_grad.setColorAt(1.0, QColor(142, 36, 170, 220))

                painter.setBrush(QBrush(bar_grad))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QRectF(x, y, bar_width, clamped_h), 1.6, 1.6)

        elif self.state in ("done", "hint"):
            painter.setPen(QPen(QColor(90, 180, 255), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            cx = self.width() - 28
            cy = self.height() // 2
            painter.drawLine(cx - 6, cy, cx - 2, cy + 4)
            painter.drawLine(cx - 2, cy + 4, cx + 6, cy - 4)

        elif self.state in ("error", "saved"):
            font_btn = QFont("Inter, Ubuntu, Cantarell, Sans-Serif", 9, QFont.Weight.Medium)
            painter.setFont(font_btn)

            if self.recovery_available:
                # 1. "Retry" button
                painter.setBrush(QBrush(QColor(24, 24, 28)))
                painter.setPen(QPen(QColor(0, 230, 118, 180), 1.0))
                painter.drawRoundedRect(self._retry_rect, 6.0, 6.0)

                painter.setPen(QColor(0, 230, 118))
                painter.drawText(self._retry_rect, int(Qt.AlignmentFlag.AlignCenter), "Retry")

                # 2. "Solutions →" button
                painter.setBrush(QBrush(QColor(24, 24, 28)))
                painter.setPen(QPen(QColor(38, 38, 46), 1.0))
                painter.drawRoundedRect(self._solutions_rect, 6.0, 6.0)

                painter.setPen(QColor(255, 205, 210))
                painter.drawText(self._solutions_rect, int(Qt.AlignmentFlag.AlignCenter), "Solutions →")
            else:
                # Single "Solutions →" button
                painter.setBrush(QBrush(QColor(24, 24, 28)))
                painter.setPen(QPen(QColor(38, 38, 46), 1.0))
                painter.drawRoundedRect(self._solutions_only_rect, 6.0, 6.0)

                painter.setPen(QColor(255, 205, 210))
                painter.drawText(self._solutions_only_rect, int(Qt.AlignmentFlag.AlignCenter), "Solutions →")
