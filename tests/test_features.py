"""
Unit and Integration Tests for FreeFlow Features:
- Audio Input Device (Microphone) Selection
- Automated GitHub Release Auto-Updater
- Startup Minimize on Boot Behavior & Autostart
"""

import os
import unittest
from pathlib import Path

from core.config import AppConfig
from core.recorder import list_input_devices, resolve_device_index, AudioRecorder
from core.updater import parse_version, is_newer_version, find_matching_asset, detect_install_type
from core.autostart import _get_exec_command, set_autostart
from core.version import APP_VERSION


class TestVersionAndUpdater(unittest.TestCase):
    """Test updater parsing, version comparison, and asset matching."""

    def test_parse_version(self):
        self.assertEqual(parse_version("v1.2.0"), (1, 2, 0))
        self.assertEqual(parse_version("1.2.0"), (1, 2, 0))
        self.assertEqual(parse_version("v2.0.0-beta"), (2, 0, 0))
        self.assertEqual(parse_version(""), (0, 0, 0))

    def test_is_newer_version(self):
        self.assertTrue(is_newer_version("v1.2.1", "1.2.0"))
        self.assertTrue(is_newer_version("v1.2.0", "1.1.0"))
        self.assertTrue(is_newer_version("2.0.0", "1.9.9"))
        self.assertFalse(is_newer_version("v1.1.0", "1.1.0"))
        self.assertFalse(is_newer_version("v1.0.5", "1.1.0"))
        self.assertFalse(is_newer_version("0.9.0", "1.0.0"))

    def test_find_matching_asset(self):
        sample_assets = [
            {"name": "FreeFlow-1.2.0-x86_64.AppImage", "browser_download_url": "https://example.com/appimage"},
            {"name": "FreeFlow-Setup-Windows.exe", "browser_download_url": "https://example.com/setup.exe"},
            {"name": "FreeFlow-windows-x64.zip", "browser_download_url": "https://example.com/win.zip"},
            {"name": "FreeFlow-1.2.0-macOS.dmg", "browser_download_url": "https://example.com/mac.dmg"},
            {"name": "freeflow_1.2.0_amd64.deb", "browser_download_url": "https://example.com/deb"},
        ]

        appimage = find_matching_asset(sample_assets, "appimage")
        self.assertIsNotNone(appimage)
        self.assertTrue(appimage["name"].endswith(".AppImage"))

        win = find_matching_asset(sample_assets, "windows_exe")
        self.assertIsNotNone(win)
        self.assertEqual(win["name"], "FreeFlow-Setup-Windows.exe")

        mac = find_matching_asset(sample_assets, "macos_app")
        self.assertIsNotNone(mac)
        self.assertTrue(mac["name"].endswith(".dmg"))

        deb = find_matching_asset(sample_assets, "deb")
        self.assertIsNotNone(deb)
        self.assertTrue(deb["name"].endswith(".deb"))

    def test_detect_install_type(self):
        itype = detect_install_type()
        # In this repository clone, it should detect 'git'
        self.assertIn(itype, ["git", "source", "appimage", "deb", "windows_exe", "macos_app"])


class TestAudioInputDevice(unittest.TestCase):
    """Test microphone device enumeration and selection."""

    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        import sys
        if QApplication.instance() is None:
            cls._qapp = QApplication(sys.argv)

    def test_list_devices(self):
        devices = list_input_devices()
        self.assertIsInstance(devices, list)
        for dev in devices:
            self.assertIn("id", dev)
            self.assertIn("name", dev)
            self.assertIn("channels", dev)
            self.assertGreater(dev["channels"], 0)

    def test_resolve_device(self):
        self.assertIsNone(resolve_device_index(None))
        self.assertIsNone(resolve_device_index("default"))
        self.assertIsNone(resolve_device_index(""))
        # Non-existent device name should safely resolve to None instead of raising
        self.assertIsNone(resolve_device_index("NonExistentMicrophone12345"))

    def test_recorder_set_device(self):
        recorder = AudioRecorder(sample_rate=16000, channels=1, device=None)
        self.assertIsNone(recorder.device)
        recorder.set_device("My Test Mic")
        self.assertEqual(recorder.device, "My Test Mic")
        recorder.set_device(None)
        self.assertIsNone(recorder.device)

    def test_no_scroll_combo_box(self):
        from ui.main_window import NoScrollComboBox
        combo = NoScrollComboBox()
        combo.addItem("Device 1")
        combo.addItem("Device 2")
        self.assertEqual(combo.currentIndex(), 0)

        # In headless test, view is not visible, so wheel event must be ignored
        class DummyEvent:
            def __init__(self):
                self.ignored = False
            def ignore(self):
                self.ignored = True

        ev = DummyEvent()
        combo.wheelEvent(ev)
        self.assertTrue(ev.ignored)
        self.assertEqual(combo.currentIndex(), 0)  # Selection did NOT change!


class TestConfigPersistence(unittest.TestCase):
    """Test configuration fields for audio device and updates."""

    def test_config_defaults(self):
        cfg = AppConfig()
        self.assertIsNone(cfg.audio_device)
        self.assertTrue(cfg.check_updates_on_startup)
        self.assertIn(cfg.auto_update_mode, ["auto", "ask"])
        self.assertFalse(cfg.start_minimized)


class TestStartupMinimizeLogic(unittest.TestCase):
    """Test startup visibility and autostart minimize bug resolution."""

    def compute_should_show(self, start_minimized_arg, is_boot_startup, config_start_minimized):
        if start_minimized_arg:
            return False
        elif is_boot_startup:
            return not config_start_minimized
        else:
            return True

    def test_minimize_on_boot_checked(self):
        # When user checks minimize on startup, on boot it should NOT show popup
        should_show = self.compute_should_show(
            start_minimized_arg=False,
            is_boot_startup=True,
            config_start_minimized=True
        )
        self.assertFalse(should_show)

    def test_minimize_on_boot_unchecked(self):
        # When user unchecks minimize on startup, on boot it SHOULD show
        should_show = self.compute_should_show(
            start_minimized_arg=False,
            is_boot_startup=True,
            config_start_minimized=False
        )
        self.assertTrue(should_show)

    def test_manual_launch_by_user(self):
        # When user clicks app manually (not on boot), it SHOULD show even if config_start_minimized is True
        should_show = self.compute_should_show(
            start_minimized_arg=False,
            is_boot_startup=False,
            config_start_minimized=True
        )
        self.assertTrue(should_show)

    def test_cli_explicit_minimized(self):
        # When CLI flag --minimized is passed, it should NOT show
        should_show = self.compute_should_show(
            start_minimized_arg=True,
            is_boot_startup=False,
            config_start_minimized=False
        )
        self.assertFalse(should_show)

    def test_autostart_exec_command(self):
        cmd_min = _get_exec_command(start_minimized=True)
        self.assertIn("--autostart", cmd_min)
        self.assertIn("--minimized", cmd_min)

        cmd_vis = _get_exec_command(start_minimized=False)
        self.assertIn("--autostart", cmd_vis)
        self.assertNotIn("--minimized", cmd_vis)


class TestTroubleshootingAndErrorDiagnostics(unittest.TestCase):
    """Test error categorization, secret redaction, and GitHub issue generation."""

    def test_sanitize_error_text_redacts_api_key(self):
        from core.troubleshooting import sanitize_error_text
        secret_msg = "Error 401: Invalid API Key with key gsk_AbCdEf1234567890XyZ provided."
        sanitized = sanitize_error_text(secret_msg)
        self.assertNotIn("gsk_AbCdEf1234567890XyZ", sanitized)
        self.assertIn("gsk_<REDACTED_API_KEY>", sanitized)

    def test_diagnose_invalid_api_key(self):
        from core.troubleshooting import diagnose_error
        err = "AuthenticationError: Error code: 401 - {'error': {'message': 'Invalid API Key', 'code': 'invalid_api_key'}}"
        diag = diagnose_error(err)
        self.assertEqual(diag.category, "INVALID_API_KEY")
        self.assertIn("Invalid or Missing Groq API Key", diag.title)
        self.assertIn("console.groq.com/keys", diag.steps[2])
        self.assertIn("https://github.com/BheeshamKS/FreeFlow/issues/new", diag.github_issue_url)

    def test_diagnose_network_firewall(self):
        from core.troubleshooting import diagnose_error
        err = "groq.APIConnectionError: Connection error. WinError 10060 - A connection attempt failed because the connected party did not properly respond."
        diag = diagnose_error(err)
        self.assertEqual(diag.category, "NETWORK_FIREWALL")
        self.assertIn("Firewall", diag.title)
        self.assertTrue(any("Windows Defender" in s for s in diag.steps))

    def test_diagnose_rate_limit(self):
        from core.troubleshooting import diagnose_error
        err = "RateLimitError: Error code: 429 - {'error': {'message': 'Rate limit reached'}}"
        diag = diagnose_error(err)
        self.assertEqual(diag.category, "RATE_LIMIT")
        self.assertIn("Rate Limit", diag.title)

    def test_diagnose_audio_empty(self):
        from core.troubleshooting import diagnose_error
        err = "ValueError: Recorded audio file is empty."
        diag = diagnose_error(err)
        self.assertEqual(diag.category, "AUDIO_EMPTY")
        self.assertIn("Microphone Silence", diag.title)

    def test_diagnose_model_unavailable(self):
        from core.troubleshooting import diagnose_error
        err = "Error code: 404 - {'error': {'message': 'The model whisper-legacy does not exist or has been decommissioned'}}"
        diag = diagnose_error(err)
        self.assertEqual(diag.category, "MODEL_ERROR")

    def test_github_issue_url_format(self):
        from core.troubleshooting import generate_github_issue_url
        url = generate_github_issue_url("Windows SSL Timeout", "NETWORK_FIREWALL", "Connection refused at api.groq.com:443")
        self.assertTrue(url.startswith("https://github.com/BheeshamKS/FreeFlow/issues/new?"))
        self.assertIn("Windows+SSL+Timeout", url)
        self.assertIn("FreeFlow+Version", url)

    def test_diagnose_empty_returns_common_guide_not_error(self):
        from core.troubleshooting import diagnose_error
        diag = diagnose_error("")
        self.assertFalse(diag.is_error)
        self.assertNotIn("Transcription Error", diag.title)
        self.assertIn("Groq API Key Setup", diag.title)

        diag_check = diagnose_error("Normal Diagnostics Check")
        self.assertFalse(diag_check.is_error)
        self.assertNotIn("Transcription Error", diag_check.title)

    def test_get_common_diagnostic_topics(self):
        from core.troubleshooting import get_common_diagnostic, COMMON_TOPICS
        self.assertIn("api_key", COMMON_TOPICS)
        self.assertIn("connection", COMMON_TOPICS)
        self.assertIn("microphone", COMMON_TOPICS)
        self.assertIn("injection", COMMON_TOPICS)
        self.assertIn("rate_limit", COMMON_TOPICS)

        conn_diag = get_common_diagnostic("connection")
        self.assertFalse(conn_diag.is_error)
        self.assertIn("Windows Firewall", conn_diag.title)


class TestActiveTextBoxAndSmartClipboard(unittest.TestCase):
    """Test active input box detection and smart clipboard fallback."""

    def test_inject_or_clipboard_when_no_text_box_active(self):
        from core.injector import TextInjector
        injector = TextInjector()
        # Mock is_text_box_active to return False (no text box active)
        injector.is_text_box_active = lambda: False

        copied_payload = []
        injector.copy_to_clipboard = lambda t: (copied_payload.append(t), True)[1]

        success, action = injector.inject_or_clipboard("Test transcription text")
        self.assertTrue(success)
        self.assertEqual(action, "copied_to_clipboard")
        self.assertEqual(copied_payload, ["Test transcription text"])

    def test_inject_or_clipboard_when_text_box_is_active(self):
        from core.injector import TextInjector
        injector = TextInjector()
        # Mock is_text_box_active to return True (text box IS active)
        injector.is_text_box_active = lambda: True

        injected_calls = []
        injector.inject = lambda t: (injected_calls.append(t), True)[1]

        success, action = injector.inject_or_clipboard("Dictated into active box")
        self.assertTrue(success)
        self.assertEqual(action, "injected")
        self.assertEqual(injected_calls, ["Dictated into active box"])

    def test_copy_to_clipboard_empty_returns_false(self):
        from core.injector import TextInjector
        injector = TextInjector()
        self.assertFalse(injector.copy_to_clipboard(""))

    def test_linux_active_text_box_desktop_detection(self):
        from unittest.mock import patch
        import subprocess
        from core.injector import TextInjector

        injector = TextInjector()

        # Simulate xdotool returning a window ID, but xprop says it's DESKTOP
        def mock_subprocess_run(cmd, *args, **kwargs):
            if cmd[0] == "xdotool":
                return subprocess.CompletedProcess(cmd, 0, stdout="123456\n", stderr="")
            elif cmd[0] == "xprop":
                return subprocess.CompletedProcess(cmd, 0, stdout="_NET_WM_WINDOW_TYPE(ATOM) = _NET_WM_WINDOW_TYPE_DESKTOP\n", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")

        with patch("shutil.which", return_value="/usr/bin/mock"), \
             patch("subprocess.run", side_effect=mock_subprocess_run):
            self.assertFalse(injector._is_text_box_active_linux())

    def test_linux_active_text_box_app_window_detection(self):
        from unittest.mock import patch
        import subprocess
        from core.injector import TextInjector

        injector = TextInjector()

        # Simulate normal application window (e.g. gedit or browser)
        def mock_subprocess_run(cmd, *args, **kwargs):
            if cmd[0] == "xdotool":
                return subprocess.CompletedProcess(cmd, 0, stdout="987654\n", stderr="")
            elif cmd[0] == "xprop":
                return subprocess.CompletedProcess(cmd, 0, stdout="_NET_WM_WINDOW_TYPE_NORMAL\nWM_CLASS = \"gedit\"\n", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")

        with patch("shutil.which", return_value="/usr/bin/mock"), \
             patch("subprocess.run", side_effect=mock_subprocess_run):
            self.assertTrue(injector._is_text_box_active_linux())


class TestHUDEnhancements(unittest.TestCase):
    """Test HUD error state and solutions signal."""

    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        import sys
        if QApplication.instance() is None:
            cls._qapp = QApplication(sys.argv)

    def test_hud_error_state_and_solutions_request(self):
        from ui.hud import RecordingHUD
        from PyQt6.QtCore import Qt, QPointF
        from PyQt6.QtGui import QMouseEvent

        hud = RecordingHUD()
        hud.set_error("Invalid Groq API Key", error_details="401 Unauthorized Key")
        self.assertEqual(hud.state, "error")
        self.assertEqual(hud.status_message, "Invalid Groq API Key")
        self.assertEqual(hud._last_error_details, "401 Unauthorized Key")

        # Emitted signal check on mouse click
        received_errors = []
        hud.solutions_requested.connect(lambda err: received_errors.append(err))

        click_ev = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(20.0, 20.0),
            QPointF(20.0, 20.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier
        )
        hud.mousePressEvent(click_ev)
        self.assertEqual(received_errors, ["401 Unauthorized Key"])
        hud.hide_hud()

    def test_hud_wayland_uses_top_level_window_flags(self):
        """On Wayland (KDE Plasma / KWin), ToolTip creates a parentless popup that never shows."""
        from unittest.mock import patch
        from PyQt6.QtCore import Qt
        from ui.hud import RecordingHUD

        with patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-1"}):
            hud = RecordingHUD()
            flags = hud.windowFlags()
            window_type = flags & Qt.WindowType.WindowType_Mask
            self.assertEqual(window_type, Qt.WindowType.Window)
            self.assertNotEqual(window_type, Qt.WindowType.ToolTip)
            self.assertTrue(bool(flags & Qt.WindowType.FramelessWindowHint))
            self.assertTrue(bool(flags & Qt.WindowType.WindowStaysOnTopHint))
            hud.hide_hud()

        with patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11", "WAYLAND_DISPLAY": ""}):
            hud_x11 = RecordingHUD()
            window_type = hud_x11.windowFlags() & Qt.WindowType.WindowType_Mask
            self.assertEqual(window_type, Qt.WindowType.ToolTip)
            hud_x11.hide_hud()

    def test_hud_error_buttons_hitbox_matches_layout(self):
        from PyQt6.QtCore import Qt, QPointF
        from PyQt6.QtGui import QMouseEvent
        from ui.hud import RecordingHUD

        hud = RecordingHUD()
        hud.set_error("Error", error_details="detail", recovery_available=True)
        retry_hits, sol_hits = [], []
        hud.retry_requested.connect(lambda: retry_hits.append(True))
        hud.solutions_requested.connect(lambda d: sol_hits.append(d))

        # Retry button area from layout
        c = hud._retry_rect.center()
        hud.mousePressEvent(QMouseEvent(
            QMouseEvent.Type.MouseButtonPress, c, c,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier
        ))
        self.assertEqual(retry_hits, [True])
        self.assertEqual(sol_hits, [])

        # Solutions button area from layout
        hud.set_error("Error", error_details="detail", recovery_available=True)
        c = hud._solutions_rect.center()
        hud.mousePressEvent(QMouseEvent(
            QMouseEvent.Type.MouseButtonPress, c, c,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier
        ))
        self.assertEqual(sol_hits, ["detail"])
        hud.hide_hud()

    def test_kwin_scripts_match_hud_caption_prefix(self):
        """KWin reports the HUD caption as 'FreeFlow HUD — FreeFlow' on Wayland."""
        from ui.hud import (
            is_hud_caption, KWIN_HUD_MONITOR_SCRIPT, KWIN_HUD_POSITION_SCRIPT
        )
        self.assertTrue(is_hud_caption("FreeFlow HUD"))
        self.assertTrue(is_hud_caption("FreeFlow HUD — FreeFlow"))
        self.assertFalse(is_hud_caption("FreeFlow"))
        self.assertFalse(is_hud_caption("FreeFlow Hub"))
        self.assertFalse(is_hud_caption(""))
        for script in (KWIN_HUD_MONITOR_SCRIPT, KWIN_HUD_POSITION_SCRIPT):
            self.assertIn('indexOf("FreeFlow HUD") === 0', script)
            self.assertNotIn('caption === "FreeFlow HUD"', script)

    def test_clipboard_restore_timing(self):
        """Wayland keeps dictated text on the clipboard; restore waits >= 1.5s."""
        from core.injector import (
            CLIPBOARD_RESTORE_DELAY_SECONDS, should_restore_clipboard
        )
        self.assertGreaterEqual(CLIPBOARD_RESTORE_DELAY_SECONDS, 1.5)
        self.assertFalse(should_restore_clipboard(True, True))
        self.assertFalse(should_restore_clipboard(False, False))
        self.assertTrue(should_restore_clipboard(True, False))

    def test_troubleshooting_dialog_presentation(self):
        from core.troubleshooting import diagnose_error
        from ui.troubleshooting_dialog import TroubleshootingDialog

        diag = diagnose_error("AuthenticationError: 401 Invalid API Key")
        dlg = TroubleshootingDialog(parent=None, diagnostic=diag)
        self.assertIn("Invalid or Missing Groq API Key", dlg.windowTitle())
        self.assertEqual(dlg.diagnostic.category, "INVALID_API_KEY")

        # Test copy diagnostic details
        dlg._copy_diagnostic_details()
        self.assertFalse(dlg.lbl_test_result.isHidden())
        self.assertIn("copied to clipboard", dlg.lbl_test_result.text())

        # Test switching to connection topic
        dlg._select_topic("connection")
        self.assertIn("Windows Firewall", dlg.lbl_title.text())
        self.assertFalse(dlg.diagnostic.is_error)

        # Test error simulation signal
        simulated = []
        dlg.simulate_error_requested.connect(lambda msg: simulated.append(msg))
        dlg.simulate_error_requested.emit("Simulated Test Error")
        self.assertEqual(simulated, ["Simulated Test Error"])
        dlg.close()


class TestAudioRecoveryAndRetry(unittest.TestCase):
    """Test audio preservation, recovery caching, HUD retry button, and tray click behavior."""

    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        import sys
        if QApplication.instance() is None:
            cls._qapp = QApplication(sys.argv)

    def test_recovery_audio_path(self):
        from core.platform import get_recovery_audio_path
        path = get_recovery_audio_path()
        self.assertIsNotNone(path)
        self.assertTrue(str(path).endswith(".wav"))
        self.assertTrue(path.parent.exists())

    def test_hud_retry_button_click(self):
        from ui.hud import RecordingHUD
        from PyQt6.QtCore import Qt, QPointF
        from PyQt6.QtGui import QMouseEvent

        hud = RecordingHUD()
        hud.set_error("Connection Error", error_details="Timeout", recovery_available=True)
        self.assertTrue(hud.recovery_available)

        retry_signals = []
        solutions_signals = []
        hud.retry_requested.connect(lambda: retry_signals.append(True))
        hud.solutions_requested.connect(lambda msg: solutions_signals.append(msg))

        # Click inside the retry button (x = width - 200 + 10, y = 20)
        click_retry = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(float(hud.width() - 170), 22.0),
            QPointF(float(hud.width() - 170), 22.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier
        )
        hud.mousePressEvent(click_retry)
        self.assertEqual(retry_signals, [True])
        self.assertEqual(solutions_signals, [])

        # Click inside the solutions button (x = width - 30, y = 20)
        click_sol = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(float(hud.width() - 30), 22.0),
            QPointF(float(hud.width() - 30), 22.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier
        )
        hud.mousePressEvent(click_sol)
        self.assertEqual(solutions_signals, ["Timeout"])
        hud.hide_hud()

    def test_tray_double_click_and_trigger(self):
        from ui.tray import SystemTrayController
        from PyQt6.QtWidgets import QSystemTrayIcon

        cfg = AppConfig()
        tray = SystemTrayController(cfg)

        hub_signals = []
        retry_signals = []
        tray.open_hub_requested.connect(lambda: hub_signals.append("hub"))
        tray.retry_transcription_requested.connect(lambda: retry_signals.append("retry"))

        # Test DoubleClick activates Hub
        tray._on_tray_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
        self.assertEqual(hub_signals, ["hub"])

        # Test Single Click / Trigger activates Hub
        tray._on_tray_activated(QSystemTrayIcon.ActivationReason.Trigger)
        self.assertEqual(hub_signals, ["hub", "hub"])

        # Test recovery audio tray action
        tray.set_recovery_audio_available(True, duration=125.0)
        self.assertTrue(tray.retry_action.isVisible())
        self.assertIn("2m 05s", tray.retry_action.text())

        tray.retry_action.trigger()
        self.assertEqual(retry_signals, ["retry"])

        tray.set_recovery_audio_available(False)
        self.assertFalse(tray.retry_action.isVisible())

    def test_main_window_recovery_banner(self):
        from ui.main_window import MainWindow
        from core.history import HistoryManager

        cfg = AppConfig()
        hist = HistoryManager()
        win = MainWindow(cfg, hist)

        retry_signals = []
        win.retry_transcription_requested.connect(lambda: retry_signals.append("retry"))

        # Banner should be hidden initially
        self.assertTrue(win.btn_retry_recovery.isHidden())

        # Set recovery available
        win.set_recovery_audio_available(True, duration=90.0)
        self.assertFalse(win.btn_retry_recovery.isHidden())
        self.assertIn("1m 30s", win.btn_retry_recovery.text())

        # Trigger button click
        win.btn_retry_recovery.click()
        self.assertEqual(retry_signals, ["retry"])

        # Clear recovery
        win.set_recovery_audio_available(False)
        self.assertTrue(win.btn_retry_recovery.isHidden())
        win.close()

    def test_troubleshooting_dialog_recovery_card(self):
        import tempfile
        from ui.troubleshooting_dialog import TroubleshootingDialog
        from core.troubleshooting import diagnose_error

        # Create temporary dummy WAV file
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"RIFFdummydataWAVEfmt ")
            dummy_path = f.name

        try:
            diag = diagnose_error("APIConnectionError: network down")
            dlg = TroubleshootingDialog(
                parent=None,
                diagnostic=diag,
                recovery_audio_path=dummy_path,
                recovery_audio_duration=75.0
            )

            # Check that recovery card exists
            self.assertTrue(hasattr(dlg, "recovery_card"))
            self.assertTrue(hasattr(dlg, "btn_retry_transcribe"))

            retry_signals = []
            dlg.retry_transcription_requested.connect(lambda: retry_signals.append("retry"))
            dlg.btn_retry_transcribe.click()
            self.assertEqual(retry_signals, ["retry"])
            dlg.close()
        finally:
            if os.path.exists(dummy_path):
                os.unlink(dummy_path)


class TestSingleInstanceAndLauncher(unittest.TestCase):
    """Test SingleInstanceGuard IPC, send_activation method, and desktop launcher integration."""

    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        import sys
        if QApplication.instance() is None:
            cls._qapp = QApplication(sys.argv)

    def test_single_instance_guard_api(self):
        from core.single_instance import SingleInstanceGuard
        guard = SingleInstanceGuard("test_ipc_guard")
        self.assertTrue(hasattr(guard, "acquire"))
        self.assertTrue(hasattr(guard, "send_activation"))
        self.assertTrue(hasattr(guard, "cleanup"))
        guard.cleanup()

    def test_desktop_launcher_creation(self):
        import tempfile
        from core.autostart import ensure_desktop_launcher
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp_dir:
            launcher_path = ensure_desktop_launcher(target_dir=Path(tmp_dir))
            self.assertIsNotNone(launcher_path)
            self.assertTrue(launcher_path.exists())
            content = launcher_path.read_text(encoding="utf-8")
            self.assertIn("Name=FreeFlow", content)
            self.assertIn("Exec=", content)
            # Standard launcher must NOT contain autostart/minimized flags so it always presents the app
            self.assertNotIn("--autostart", content)
            self.assertNotIn("--minimized", content)

    def test_onboarding_wizard_import_and_instantiation(self):
        from ui.onboarding import OnboardingWizard
        cfg = AppConfig(groq_api_key="gsk_test_key_123")
        wiz = OnboardingWizard(cfg)
        self.assertIsNotNone(wiz)
        self.assertEqual(wiz.current_step, 0)


class TestThemeAndFreeFlowPocketIntegration(unittest.TestCase):
    """Test unified design tokens, assets standardization, and FreeFlow Pocket documentation."""

    def test_design_tokens_parity(self):
        from core.theme import (
            DARK_BACKGROUND, DARK_SURFACE, DARK_CARD, DARK_CARD_BORDER,
            PRIMARY_BLUE, ACCENT_GREEN, ACCENT_VIOLET, get_application_stylesheet
        )
        self.assertEqual(DARK_BACKGROUND, "#000000")
        self.assertEqual(DARK_SURFACE, "#0E0E12")
        self.assertEqual(DARK_CARD, "#18181C")
        self.assertEqual(DARK_CARD_BORDER, "#26262E")
        self.assertEqual(PRIMARY_BLUE, "#5AB4FF")
        self.assertEqual(ACCENT_GREEN, "#00E676")
        self.assertEqual(ACCENT_VIOLET, "#D500F9")

        stylesheet = get_application_stylesheet()
        self.assertIn("#000000", stylesheet)
        self.assertIn("#5AB4FF", stylesheet)
        self.assertIn("#18181C", stylesheet)

    def test_assets_standardization(self):
        root = Path(__file__).resolve().parent.parent
        assets_dir = root / "assets"
        self.assertTrue((assets_dir / "logo.svg").exists(), "assets/logo.svg must exist")
        self.assertTrue((assets_dir / "icon.png").exists(), "assets/icon.png must exist")
        self.assertTrue((assets_dir / "icon.ico").exists(), "assets/icon.ico must exist")

        # Unused legacy logos must be purged
        self.assertFalse((assets_dir / "Logo.svg").exists(), "assets/Logo.svg should be purged")
        self.assertFalse((assets_dir / "Logo.vectorcraft").exists(), "assets/Logo.vectorcraft should be purged")

        # Recording microphone assets must be preserved
        self.assertTrue((assets_dir / "icon_recording.png").exists())
        self.assertTrue((assets_dir / "icon_processing.png").exists())

    def test_readme_freeflow_pocket_links(self):
        root = Path(__file__).resolve().parent.parent
        readme_path = root / "README.md"
        self.assertTrue(readme_path.exists())
        content = readme_path.read_text(encoding="utf-8")

        self.assertIn("https://github.com/BheeshamKS/FreeFlow-Pocket", content)
        self.assertIn("https://github.com/BheeshamKS/FreeFlow-Pocket/releases/latest", content)
        # Verify no direct APK download link is given
        self.assertNotIn(".apk", content)


class TestTranscriberFoundation(unittest.TestCase):
    """Test transcriber interface, factory selection, error kinds, and Groq backend."""

    def _make_audio(self, size=256):
        import tempfile
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.write(fd, b"RIFF" + b"\x00" * (size - 4))
        os.close(fd)
        self.addCleanup(lambda: os.path.exists(path) and os.unlink(path))
        return path

    def test_factory_default_is_groq(self):
        from core.transcriber import create_transcriber, GroqTranscriber
        t = create_transcriber(AppConfig(groq_api_key="gsk_test"))
        self.assertIsInstance(t, GroqTranscriber)
        self.assertEqual(t.model, "whisper-large-v3")
        t.close()

    def test_factory_unknown_engine_falls_back_to_groq(self):
        from core.transcriber import create_transcriber, GroqTranscriber
        for engine in ("", None, "something-else", "openai"):
            with self.subTest(engine=engine):
                t = create_transcriber(AppConfig(engine=engine, groq_api_key="gsk_test"))
                self.assertIsInstance(t, GroqTranscriber)
                t.close()

    def test_factory_local_uses_local_transcriber(self):
        import sys
        import types
        from unittest import mock
        from core.transcriber import create_transcriber

        captured = {}

        class FakeLocalTranscriber:
            def __init__(self, model_name=None, vad_filter=None, custom_vocabulary=None):
                captured["model_name"] = model_name
                captured["vad_filter"] = vad_filter
                captured["custom_vocabulary"] = custom_vocabulary

            def transcribe(self, audio_path, language=None, options=None):
                return "local text"

            def close(self):
                pass

        module = types.ModuleType("core.local_transcriber")
        module.LocalTranscriber = FakeLocalTranscriber
        cfg = AppConfig(engine="local", local_model="small", vad_filter=False, custom_vocabulary="React")
        with mock.patch.dict(sys.modules, {"core.local_transcriber": module}):
            transcriber = create_transcriber(cfg)

        self.assertIsInstance(transcriber, FakeLocalTranscriber)
        self.assertEqual(captured, {
            "model_name": "small",
            "vad_filter": False,
            "custom_vocabulary": "React",
        })

    def test_factory_local_missing_faster_whisper_raises_model_missing(self):
        import sys
        from unittest import mock
        from core.transcriber import create_transcriber, TranscriptionError

        # Force the lazy import of core.local_transcriber to fail (not installed)
        with mock.patch.dict(sys.modules):
            sys.modules["core.local_transcriber"] = None
            with self.assertRaises(TranscriptionError) as ctx:
                create_transcriber(AppConfig(engine="local"))
        self.assertEqual(ctx.exception.kind, "model_missing")
        self.assertTrue(str(ctx.exception))

    def test_factory_local_import_error_and_missing_model_map_to_model_missing(self):
        import sys
        import types
        from unittest import mock
        from core.transcriber import create_transcriber, TranscriptionError

        class ImportFailingLocal:
            def __init__(self, **kwargs):
                raise ImportError("No module named 'faster_whisper'")

        module = types.ModuleType("core.local_transcriber")
        module.LocalTranscriber = ImportFailingLocal
        with mock.patch.dict(sys.modules, {"core.local_transcriber": module}):
            with self.assertRaises(TranscriptionError) as ctx:
                create_transcriber(AppConfig(engine="local"))
        self.assertEqual(ctx.exception.kind, "model_missing")

        class NoModelLocal:
            def __init__(self, **kwargs):
                raise RuntimeError("No model downloaded for 'small'")

        module.LocalTranscriber = NoModelLocal
        with mock.patch.dict(sys.modules, {"core.local_transcriber": module}):
            with self.assertRaises(TranscriptionError) as ctx:
                create_transcriber(AppConfig(engine="local"))
        self.assertEqual(ctx.exception.kind, "model_missing")

    def test_factory_local_propagates_transcription_error_kind(self):
        import sys
        import types
        from unittest import mock
        from core.transcriber import create_transcriber, TranscriptionError

        class FailingLocal:
            def __init__(self, **kwargs):
                raise TranscriptionError("Model files missing", kind="model_missing")

        module = types.ModuleType("core.local_transcriber")
        module.LocalTranscriber = FailingLocal
        with mock.patch.dict(sys.modules, {"core.local_transcriber": module}):
            with self.assertRaises(TranscriptionError) as ctx:
                create_transcriber(AppConfig(engine="local"))
        self.assertEqual(ctx.exception.kind, "model_missing")
        self.assertEqual(str(ctx.exception), "Model files missing")

    def test_transcription_error_kinds(self):
        from core.transcriber import TranscriptionError, ERROR_KINDS
        for kind in ERROR_KINDS:
            err = TranscriptionError("msg", kind=kind)
            self.assertEqual(err.kind, kind)
            self.assertEqual(err.message, "msg")
            self.assertEqual(str(err), "msg")
        self.assertEqual(TranscriptionError("x").kind, "unknown")
        self.assertEqual(TranscriptionError("x", kind="bogus").kind, "unknown")

    def test_groq_transcriber_error_kind_mapping(self):
        from unittest import mock
        from core.transcriber import GroqTranscriber, TranscriptionError

        path = self._make_audio()
        transcriber = GroqTranscriber("gsk_test")

        class AuthenticationError(Exception):
            pass

        class APIConnectionError(Exception):
            pass

        class FakeHTTPError(Exception):
            def __init__(self, message, status_code):
                super().__init__(message)
                self.status_code = status_code

        cases = [
            (AuthenticationError("Invalid API Key"), "auth"),
            (APIConnectionError("Connection error."), "network"),
            (FakeHTTPError("Payload too large", 413), "too_large"),
            (FakeHTTPError("The model whisper-x does not exist", 404), "model_missing"),
            (ValueError("something unexpected"), "unknown"),
        ]
        for exc, expected_kind in cases:
            with self.subTest(kind=expected_kind):
                with mock.patch.object(transcriber._service, "transcribe", side_effect=exc):
                    with self.assertRaises(TranscriptionError) as ctx:
                        transcriber.transcribe(path)
                self.assertEqual(ctx.exception.kind, expected_kind)
                self.assertEqual(str(ctx.exception), str(exc))
        transcriber.close()

    def test_groq_transcriber_missing_key_and_too_large(self):
        from core.transcriber import GroqTranscriber, TranscriptionError, GROQ_MAX_FILE_BYTES

        path = self._make_audio()
        with self.assertRaises(TranscriptionError) as ctx:
            GroqTranscriber("").transcribe(path)
        self.assertEqual(ctx.exception.kind, "auth")

        os.truncate(path, GROQ_MAX_FILE_BYTES + 1)
        with self.assertRaises(TranscriptionError) as ctx:
            GroqTranscriber("gsk_test").transcribe(path)
        self.assertEqual(ctx.exception.kind, "too_large")

    def test_groq_transcriber_passes_custom_vocabulary_as_prompt(self):
        path = self._make_audio()
        from core.transcriber import GroqTranscriber

        captured = {}

        class FakeTranscriptions:
            def create(self, **kwargs):
                captured.clear()
                captured.update(kwargs)
                return "  hello world  "

        class FakeAudio:
            transcriptions = FakeTranscriptions()

        class FakeClient:
            audio = FakeAudio()

        transcriber = GroqTranscriber(
            "gsk_test", model="whisper-large-v3", custom_vocabulary="React, Supabase"
        )
        transcriber._service._client = FakeClient()

        text = transcriber.transcribe(path, language="en")
        self.assertEqual(text, "hello world")
        self.assertEqual(captured["prompt"], "React, Supabase")
        self.assertEqual(captured["language"], "en")
        self.assertEqual(captured["model"], "whisper-large-v3")

        transcriber.transcribe(path)
        self.assertEqual(captured["prompt"], "React, Supabase")
        self.assertNotIn("language", captured)
        transcriber.close()

    def test_groq_worker_propagates_error_kind(self):
        from core.groq_client import GroqWorker
        from core.transcriber import Transcriber, TranscriptionError

        class FailingTranscriber(Transcriber):
            def transcribe(self, audio_path, language=None, options=None):
                raise TranscriptionError("Invalid API key", kind="auth")

        worker = GroqWorker(AppConfig(), "audio.wav", transcriber=FailingTranscriber())
        errors, statuses = [], []
        worker.error.connect(errors.append)
        worker.status_changed.connect(statuses.append)
        worker.run()

        self.assertEqual(errors, ["Invalid API key"])
        self.assertEqual(worker.error_kind, "auth")
        self.assertIn("error", statuses)

    def test_groq_worker_applies_cleanup_only_when_enabled(self):
        from core.groq_client import GroqWorker
        from core.transcriber import Transcriber

        class MockTranscriber(Transcriber):
            def transcribe(self, audio_path, language=None, options=None):
                return "um, hello world."

        for enabled, expected in ((True, "Hello world."), (False, "um, hello world.")):
            with self.subTest(enabled=enabled):
                worker = GroqWorker(
                    AppConfig(cleanup_enabled=enabled), "a.wav", transcriber=MockTranscriber()
                )
                output = []
                worker.completed.connect(output.append)
                worker.run()
                self.assertEqual(output, [expected])


class TestTranscriberConfig(unittest.TestCase):
    """Test new config fields, old config compatibility, and roundtrip persistence."""

    def test_config_new_field_defaults(self):
        cfg = AppConfig()
        self.assertEqual(cfg.engine, "groq")
        self.assertEqual(cfg.local_model, "")
        self.assertTrue(cfg.vad_filter)
        self.assertTrue(cfg.fallback_enabled)
        self.assertEqual(cfg.output_style, "native")
        self.assertEqual(cfg.custom_vocabulary, "")
        self.assertEqual(cfg.retranscribe_hotkey, "alt+shift+r")
        self.assertEqual(cfg.recording_retention_hours, 24)
        self.assertFalse(cfg.cleanup_enabled)

    def test_old_config_file_without_new_keys_loads(self):
        import tempfile
        from PyQt6.QtCore import QSettings

        with tempfile.TemporaryDirectory() as tmp:
            s = QSettings(os.path.join(tmp, "old.ini"), QSettings.Format.IniFormat)
            s.setValue("transcription_model", "whisper-large-v3-turbo")
            s.setValue("hotkey_key", "KEY_SPACE")
            s.setValue("format_text", "true")
            s.setValue("cleanup_enabled", "false")
            s.sync()
            cfg = AppConfig.load(settings=s)

        self.assertEqual(cfg.transcription_model, "whisper-large-v3-turbo")
        self.assertEqual(cfg.hotkey_key, "KEY_SPACE")
        self.assertTrue(cfg.format_text)
        self.assertEqual(cfg.engine, "groq")
        self.assertEqual(cfg.local_model, "")
        self.assertTrue(cfg.vad_filter)
        self.assertTrue(cfg.fallback_enabled)
        self.assertEqual(cfg.output_style, "native")
        self.assertEqual(cfg.custom_vocabulary, "")
        self.assertEqual(cfg.retranscribe_hotkey, "alt+shift+r")
        self.assertEqual(cfg.recording_retention_hours, 24)
        self.assertFalse(cfg.cleanup_enabled)

    def test_config_new_fields_roundtrip(self):
        import tempfile
        from PyQt6.QtCore import QSettings

        cfg = AppConfig(
            engine="local",
            local_model="small",
            vad_filter=False,
            fallback_enabled=False,
            output_style="roman_urdu",
            custom_vocabulary="React, Supabase",
            retranscribe_hotkey="ctrl+shift+r",
            recording_retention_hours=48,
            cleanup_enabled=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            ini = os.path.join(tmp, "new.ini")
            s = QSettings(ini, QSettings.Format.IniFormat)
            cfg.save(settings=s)
            s.sync()
            loaded = AppConfig.load(settings=QSettings(ini, QSettings.Format.IniFormat))

        self.assertEqual(loaded.engine, "local")
        self.assertEqual(loaded.local_model, "small")
        self.assertFalse(loaded.vad_filter)
        self.assertFalse(loaded.fallback_enabled)
        self.assertEqual(loaded.output_style, "roman_urdu")
        self.assertEqual(loaded.custom_vocabulary, "React, Supabase")
        self.assertEqual(loaded.retranscribe_hotkey, "ctrl+shift+r")
        self.assertEqual(loaded.recording_retention_hours, 48)
        self.assertTrue(loaded.cleanup_enabled)


class TestLightCleanup(unittest.TestCase):
    """Test the pure clean_text helper."""

    def test_clean_text_cases(self):
        from core.cleanup import clean_text

        cases = {
            "": "",
            "   ": "",
            "um": "",
            "Um, hello world.": "Hello world.",
            "I was, uh, thinking about it.": "I was thinking about it.",
            "Hello, uh, world.": "Hello world.",
            "Hello there, um.": "Hello there.",
            "hello. how are you? i am fine!": "Hello. How are you? I am fine!",
            "i think i'm right.": "I think I'm right.",
            "The umbrella is under the table.": "The umbrella is under the table.",
            "Um, uh, okay.": "Okay.",
            "uh-huh, yes.": "Uh-huh, yes.",
            "This is UM fine, uh, really.": "This is fine really.",
            "Um... I think uh we should go.": "I think we should go.",
            "hello, um, world.": "Hello world.",
            "No fillers here.": "No fillers here.",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(clean_text(raw), expected)


class TestTranscriberControllerPath(unittest.TestCase):
    """Test the app controller path end to end with a mock backend."""

    class _Hud:
        def __init__(self):
            self.states = []
            self.errors = []

        def set_state(self, state, message=None):
            self.states.append((state, message))

        def set_error(self, message, error_details="", recovery_available=False):
            self.errors.append((message, error_details, recovery_available))

    class _Tray:
        def __init__(self):
            self.states = []
            self.notified = []

        def set_state(self, state):
            self.states.append(state)

        def notify_error(self, message):
            self.notified.append(message)

        def notify_info(self, *args, **kwargs):
            pass

        def notify_warning(self, *args, **kwargs):
            pass

        def set_recovery_audio_available(self, available, duration=0.0):
            pass

    class _Window:
        def __init__(self):
            self.states = []

        def set_app_state(self, state):
            self.states.append(state)

        def set_recovery_audio_available(self, available, duration=0.0):
            pass

    class _Injector:
        def __init__(self, action="copied_to_clipboard"):
            self.texts = []
            self.action = action

        def inject_or_clipboard(self, text):
            self.texts.append(text)
            return True, self.action

    class _History:
        def __init__(self):
            self.entries = []

        def add_entry(self, text, duration):
            self.entries.append((text, duration))

    def _make_controller(self, config):
        from app import FreeFlowApplication

        controller = FreeFlowApplication.__new__(FreeFlowApplication)
        controller.config = config
        controller.history = self._History()
        controller.injector = self._Injector()
        controller.hud = self._Hud()
        controller.tray = self._Tray()
        controller.main_window = self._Window()
        controller._transcriber = None
        controller._current_groq_worker = None
        controller._recovery_audio_path = None
        controller._recovery_audio_duration = 0.0
        controller._recovery_audio_available = False
        controller._last_error = None
        return controller

    def test_controller_end_to_end_with_mock_backend(self):
        import tempfile
        from unittest import mock
        from core.transcriber import Transcriber

        calls = {}

        class MockTranscriber(Transcriber):
            def transcribe(self, audio_path, language=None, options=None):
                calls["audio"] = audio_path
                return "um, hello world."

            def close(self):
                calls["closed"] = True

        controller = self._make_controller(
            AppConfig(engine="groq", groq_api_key="gsk_test", cleanup_enabled=True)
        )
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"RIFF" + b"\x00" * 200)
            audio_path = f.name
        self.addCleanup(lambda: os.path.exists(audio_path) and os.unlink(audio_path))

        with mock.patch("app.create_transcriber", return_value=MockTranscriber()) as factory, \
             mock.patch("app.GroqWorker.start", lambda self: self.run()):
            controller._start_transcription(audio_path, 1.5)

        factory.assert_called_once_with(controller.config)
        self.assertEqual(calls["audio"], audio_path)
        self.assertEqual(controller.history.entries, [("Hello world.", 1.5)])
        self.assertEqual(controller.injector.texts, ["Hello world."])
        self.assertEqual(controller.hud.states[-1][0], "done")

    def test_controller_local_missing_model_reports_error_without_crashing(self):
        from unittest import mock
        from core.transcriber import TranscriptionError

        controller = self._make_controller(AppConfig(engine="local"))
        with mock.patch(
            "app.create_transcriber",
            side_effect=TranscriptionError("Offline engine is not installed.", kind="model_missing"),
        ):
            controller._start_transcription("missing.wav", 1.0)

        self.assertTrue(controller.hud.errors)
        self.assertIn("Offline engine is not installed.", controller.hud.errors[0][1])
        self.assertEqual(controller.main_window.states[-1], "ready")

    def test_controller_caches_and_resets_transcriber(self):
        import tempfile
        from unittest import mock
        from core.transcriber import Transcriber

        closed = []

        class MockTranscriber(Transcriber):
            def transcribe(self, audio_path, language=None, options=None):
                return "cached"

            def close(self):
                closed.append(True)

        controller = self._make_controller(AppConfig(groq_api_key="gsk_test"))
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"RIFF" + b"\x00" * 200)
            audio_path = f.name
        self.addCleanup(lambda: os.path.exists(audio_path) and os.unlink(audio_path))

        mock_backend = MockTranscriber()
        with mock.patch("app.create_transcriber", return_value=mock_backend) as factory, \
             mock.patch("app.GroqWorker.start", lambda self: self.run()):
            controller._start_transcription(audio_path, 1.0)
            controller._start_transcription(audio_path, 1.0)
            self.assertEqual(factory.call_count, 1)
            controller._reset_transcriber()
            self.assertEqual(closed, [True])
            self.assertIsNone(controller._transcriber)


class TestOfflineModelCatalogAndRecommendation(unittest.TestCase):
    """Offline model catalog, hardware detection and recommendation rules."""

    def test_catalog_entries(self):
        from core.models import CATALOG, MODEL_ORDER, list_models
        self.assertTrue(set(MODEL_ORDER).issubset(set(CATALOG)))
        self.assertEqual(len(list_models()), len(MODEL_ORDER))
        for name in [
            "tiny", "tiny.en", "base", "base.en", "small", "small.en",
            "medium", "large-v3-turbo", "large-v3", "distil-large-v3",
        ]:
            self.assertIn(name, CATALOG)
            info = CATALOG[name]
            self.assertTrue(info.hf_repo)
            self.assertGreater(info.approx_size_mb, 0)
            self.assertTrue(info.tier)
            self.assertTrue(info.hardware)
            self.assertTrue(info.languages)
        self.assertTrue(CATALOG["tiny.en"].english_only)
        self.assertTrue(CATALOG["small.en"].english_only)
        self.assertTrue(CATALOG["distil-large-v3"].english_only)
        self.assertFalse(CATALOG["small"].english_only)
        self.assertFalse(CATALOG["large-v3-turbo"].english_only)
        self.assertIn("250 MB", CATALOG["small"].size_label)
        self.assertIn("GB", CATALOG["large-v3"].size_label)

    def test_models_dir_uses_xdg_cache(self):
        import tempfile
        from unittest import mock
        from core.models import models_dir
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
                d = models_dir()
                self.assertEqual(d, Path(tmp) / "freeflow" / "models")
                self.assertTrue(d.is_dir())

    def test_detect_hardware_probe_matrix(self):
        import time
        from unittest import mock
        from core.models import detect_hardware, CPU_ONLY_REASON

        with mock.patch("core.models._nvidia_vram_gb", return_value=8.0):
            hw = detect_hardware(cuda_probe=lambda: (True, "Working CUDA GPU verified"), timeout_s=1)
            self.assertTrue(hw.cuda_available)
            self.assertEqual(hw.cuda_vram_gb, 8.0)
            self.assertGreaterEqual(hw.cpu_cores, 1)
            self.assertGreater(hw.total_ram_gb, 0)

        hw = detect_hardware(cuda_probe=lambda: (False, CPU_ONLY_REASON), timeout_s=1)
        self.assertFalse(hw.cuda_available)
        self.assertEqual(hw.cuda_vram_gb, 0.0)
        self.assertIn("No working CUDA GPU", hw.reason)

        def broken():
            raise RuntimeError("missing cuDNN")

        hw = detect_hardware(cuda_probe=broken, timeout_s=1)
        self.assertFalse(hw.cuda_available)
        self.assertIn("CPU", hw.reason)

        def slow():
            time.sleep(0.3)
            return True, "Working CUDA GPU verified"

        hw = detect_hardware(cuda_probe=slow, timeout_s=0.05)
        self.assertFalse(hw.cuda_available)
        self.assertIn("timed out", hw.reason.lower())

    def test_recommendation_table(self):
        from core.models import HardwareInfo, recommend_model, CPU_ONLY_REASON

        cases = [
            # cpu, ram, cuda, vram, language, style, expected, upgrade
            (2, 4, False, 0, "en", "native", "base.en", None),
            (4, 8, False, 0, "en", "native", "small.en", None),
            (8, 16, False, 0, "en", "native", "small.en", None),
            (2, 6, False, 0, "en", "native", "base.en", None),
            (8, 3, False, 0, "en", "native", "base.en", None),
            (8, 1.5, False, 0, "en", "native", "tiny.en", None),
            (8, 16, True, 6, "en", "native", "large-v3-turbo", None),
            (8, 16, True, 8, "en", "native", "large-v3-turbo", "large-v3"),
            (8, 16, True, 12, "en", "native", "large-v3-turbo", "large-v3"),
            # CUDA GPU under 6 GB is treated as CPU
            (8, 16, True, 4, "en", "native", "small.en", None),
            # Language rules beat hardware rules
            (2, 4, False, 0, "ur", "native", "small", None),
            (8, 3, False, 0, "hi", "native", "small", None),
            (8, 16, True, 8, "ur", "native", "large-v3-turbo", "large-v3"),
            (8, 16, False, 0, "en", "hinglish", "small", None),
            (8, 16, False, 0, "en", "roman_urdu", "small", None),
            (8, 16, True, 8, "en", "hinglish", "large-v3-turbo", "large-v3"),
        ]
        for cpu, ram, cuda, vram, lang, style, expected, upgrade in cases:
            hw = HardwareInfo(
                cpu_cores=cpu,
                total_ram_gb=ram,
                cuda_available=cuda,
                cuda_vram_gb=vram,
                reason="Working CUDA GPU verified" if cuda else CPU_ONLY_REASON,
            )
            rec = recommend_model(hw, language=lang, output_style=style)
            label = f"cpu={cpu} ram={ram} cuda={cuda} vram={vram} lang={lang} style={style}"
            self.assertEqual(rec.model_name, expected, label)
            self.assertEqual(rec.upgrade, upgrade, label)
            self.assertNotEqual(rec.model_name, "medium", label)
            self.assertTrue(rec.reason, label)
            if lang != "en" or style != "native":
                self.assertFalse(rec.model_name.endswith(".en"), label)
            if not cuda:
                self.assertIn("No working CUDA GPU found, using CPU", rec.reason, label)

    def test_low_ram_note_in_reason(self):
        from core.models import HardwareInfo, recommend_model, CPU_ONLY_REASON
        hw = HardwareInfo(cpu_cores=8, total_ram_gb=3.0, reason=CPU_ONLY_REASON)
        rec = recommend_model(hw, language="en", output_style="native")
        self.assertEqual(rec.model_name, "base.en")
        self.assertIn("Low RAM", rec.reason)

    def test_gpu_reason_and_upgrade(self):
        from core.models import HardwareInfo, recommend_model
        hw = HardwareInfo(
            cpu_cores=8, total_ram_gb=16, cuda_available=True,
            cuda_vram_gb=8.0, reason="Working CUDA GPU verified (8 GB VRAM)",
        )
        rec = recommend_model(hw, language="en")
        self.assertEqual(rec.model_name, "large-v3-turbo")
        self.assertEqual(rec.upgrade, "large-v3")
        self.assertIn("8 GB VRAM", rec.reason)
        self.assertIn("large-v3", rec.reason)

    def test_language_wins_over_low_ram(self):
        from core.models import HardwareInfo, recommend_model, CPU_ONLY_REASON
        hw = HardwareInfo(cpu_cores=2, total_ram_gb=2.0, reason=CPU_ONLY_REASON)
        rec = recommend_model(hw, language="ur", output_style="native")
        self.assertEqual(rec.model_name, "small")
        self.assertFalse(rec.model_name.endswith(".en"))

    def test_next_smaller_model(self):
        from core.models import next_smaller_model
        self.assertEqual(next_smaller_model("large-v3"), "large-v3-turbo")
        self.assertEqual(next_smaller_model("large-v3-turbo"), "medium")
        self.assertEqual(next_smaller_model("small.en"), "base.en")
        self.assertEqual(next_smaller_model("base.en"), "tiny.en")
        self.assertIsNone(next_smaller_model("tiny"))
        self.assertIsNone(next_smaller_model("tiny.en"))


class TestOfflineDownloadManager(unittest.TestCase):
    """Download manager state machine with injectable mock downloader."""

    def _setup(self, tmp, downloader, disk_fn=None, on_update=None):
        from core.download_manager import DownloadManager
        return DownloadManager(root=Path(tmp), downloader=downloader, disk_fn=disk_fn, on_update=on_update)

    def test_nothing_downloaded_on_init(self):
        import tempfile
        from core.download_manager import STATE_NOT_DOWNLOADED
        calls = []

        def downloader(info, target, progress_cb, cancel_event):
            calls.append(info.name)

        with tempfile.TemporaryDirectory() as tmp:
            mgr = self._setup(tmp, downloader)
            self.assertEqual(calls, [])
            for state in mgr.all_states().values():
                self.assertEqual(state.state, STATE_NOT_DOWNLOADED)
                self.assertFalse(mgr.is_ready(state.name))

    def test_download_success_then_delete(self):
        import tempfile
        from core.download_manager import STATE_READY, STATE_DOWNLOADING, STATE_NOT_DOWNLOADED

        def downloader(info, target, progress_cb, cancel_event):
            self.assertEqual(Path(target).name, f"{info.name}.partial")
            progress_cb(30)
            (Path(target) / "model.bin").write_bytes(b"weights")
            progress_cb(100)

        updates = []
        with tempfile.TemporaryDirectory() as tmp:
            mgr = self._setup(tmp, downloader, on_update=lambda n, s: updates.append((n, s.state, s.progress)))
            self.assertTrue(mgr.start_download("tiny"))
            state = mgr.wait("tiny")
            self.assertEqual(state.state, STATE_READY)
            self.assertEqual(state.progress, 100.0)
            self.assertTrue(mgr.is_ready("tiny"))
            self.assertTrue((Path(tmp) / "tiny" / "model.bin").is_file())
            self.assertFalse((Path(tmp) / "tiny.partial").exists())
            self.assertTrue(any(u[1] == STATE_DOWNLOADING for u in updates))
            self.assertTrue(any(u[1] == STATE_READY for u in updates))
            # Second start is a no-op when already ready
            self.assertFalse(mgr.start_download("tiny"))
            # Delete removes files and resets state
            self.assertTrue(mgr.delete("tiny"))
            self.assertEqual(mgr.get_state("tiny").state, STATE_NOT_DOWNLOADED)
            self.assertFalse((Path(tmp) / "tiny").exists())

    def test_download_cancel(self):
        import tempfile
        import time
        from core.download_manager import STATE_CANCELLED

        def downloader(info, target, progress_cb, cancel_event):
            progress_cb(10)
            if cancel_event.wait(2.0):
                raise RuntimeError("cancelled")

        with tempfile.TemporaryDirectory() as tmp:
            mgr = self._setup(tmp, downloader)
            self.assertTrue(mgr.start_download("tiny"))
            deadline = time.time() + 2.0
            while mgr.get_state("tiny").progress < 10.0 and time.time() < deadline:
                time.sleep(0.01)
            self.assertTrue(mgr.cancel("tiny"))
            self.assertFalse(mgr.is_ready("tiny"))
            state = mgr.wait("tiny")
            self.assertEqual(state.state, STATE_CANCELLED)
            self.assertEqual(state.progress, 10.0)
            self.assertFalse((Path(tmp) / "tiny.partial").exists())
            self.assertFalse(mgr.cancel("tiny"))

    def test_download_network_error(self):
        import tempfile
        from core.download_manager import STATE_ERROR

        def downloader(info, target, progress_cb, cancel_event):
            raise ConnectionError("No network connection")

        with tempfile.TemporaryDirectory() as tmp:
            mgr = self._setup(tmp, downloader)
            self.assertTrue(mgr.start_download("tiny"))
            state = mgr.wait("tiny")
            self.assertEqual(state.state, STATE_ERROR)
            self.assertEqual(state.error_kind, "network")
            self.assertTrue(state.error)
            self.assertFalse((Path(tmp) / "tiny.partial").exists())
            self.assertFalse(mgr.is_ready("tiny"))

    def test_download_disk_full(self):
        import tempfile
        from core.download_manager import STATE_ERROR
        calls = []

        def downloader(info, target, progress_cb, cancel_event):
            calls.append(info.name)

        def tiny_disk(root):
            return (10 ** 9, 10 ** 9 - 50 * 1024 * 1024, 50 * 1024 * 1024)

        with tempfile.TemporaryDirectory() as tmp:
            mgr = self._setup(tmp, downloader, disk_fn=tiny_disk)
            self.assertFalse(mgr.start_download("tiny"))
            state = mgr.get_state("tiny")
            self.assertEqual(state.state, STATE_ERROR)
            self.assertEqual(state.error_kind, "disk_full")
            self.assertIn("disk space", state.error.lower())
            self.assertEqual(calls, [])

    def test_interrupted_partial_cleanup(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            partial = Path(tmp) / "tiny.partial"
            partial.mkdir()
            (partial / "half.bin").write_bytes(b"x")
            mgr = self._setup(tmp, lambda *a, **k: None)
            self.assertFalse(partial.exists())
            from core.download_manager import STATE_NOT_DOWNLOADED
            self.assertEqual(mgr.get_state("tiny").state, STATE_NOT_DOWNLOADED)

    def test_downloader_missing_model_bin_is_error(self):
        import tempfile
        from core.download_manager import STATE_ERROR

        def downloader(info, target, progress_cb, cancel_event):
            progress_cb(50)

        with tempfile.TemporaryDirectory() as tmp:
            mgr = self._setup(tmp, downloader)
            self.assertTrue(mgr.start_download("tiny"))
            state = mgr.wait("tiny")
            self.assertEqual(state.state, STATE_ERROR)
            self.assertTrue(state.error)

    def test_unknown_model_raises(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            mgr = self._setup(tmp, lambda *a, **k: None)
            with self.assertRaises(KeyError):
                mgr.start_download("no-such-model")


class TestLocalTranscriber(unittest.TestCase):
    """LocalTranscriber with mocked faster_whisper; no real model or network."""

    def _fake_faster_whisper(self):
        import types

        class FakeSegment:
            def __init__(self, text):
                self.text = text

        class FakeWhisperModel:
            instances = []

            def __init__(self, path, device="auto", compute_type="default", **kwargs):
                self.path = path
                self.device = device
                self.compute_type = compute_type
                self.calls = []
                FakeWhisperModel.instances.append(self)

            def transcribe(self, audio, **kwargs):
                self.calls.append((audio, kwargs))
                return iter([FakeSegment(" hello"), FakeSegment(" world ")]), None

        mod = types.ModuleType("faster_whisper")
        mod.WhisperModel = FakeWhisperModel
        return mod, FakeWhisperModel

    def test_model_missing_without_faster_whisper(self):
        import tempfile
        from unittest import mock
        from core.local_transcriber import LocalTranscriber
        with tempfile.TemporaryDirectory() as tmp:
            tr = LocalTranscriber("tiny", models_dir=tmp, device="cpu")
            with mock.patch.dict("sys.modules", {"faster_whisper": None}):
                with self.assertRaises(Exception) as ctx:
                    tr.transcribe("clip.wav")
            self.assertEqual(getattr(ctx.exception, "kind", None), "model_missing")

    def test_model_not_downloaded_raises_model_missing(self):
        import tempfile
        from unittest import mock
        from core.local_transcriber import LocalTranscriber
        fake_mod, _ = self._fake_faster_whisper()
        with tempfile.TemporaryDirectory() as tmp:
            tr = LocalTranscriber("tiny", models_dir=tmp, device="cpu")
            with mock.patch.dict("sys.modules", {"faster_whisper": fake_mod}):
                with self.assertRaises(Exception) as ctx:
                    tr.transcribe("clip.wav")
            self.assertEqual(getattr(ctx.exception, "kind", None), "model_missing")
            self.assertIn("not downloaded", str(ctx.exception))

    def test_transcribe_passes_options_and_keeps_model_warm(self):
        import tempfile
        from unittest import mock
        from core.local_transcriber import LocalTranscriber
        fake_mod, FakeWhisperModel = self._fake_faster_whisper()
        with tempfile.TemporaryDirectory() as tmp:
            model_path = Path(tmp) / "tiny"
            model_path.mkdir()
            (model_path / "model.bin").write_bytes(b"weights")
            tr = LocalTranscriber(
                "tiny", vad_filter=True, custom_vocabulary="React Supabase",
                models_dir=tmp, device="cpu",
            )
            with mock.patch.dict("sys.modules", {"faster_whisper": fake_mod}):
                text = tr.transcribe("a.wav", language="en")
                self.assertEqual(text, "hello world")
                text2 = tr.transcribe("b.wav", options={"vad_filter": False})
                self.assertEqual(text2, "hello world")
                self.assertEqual(len(FakeWhisperModel.instances), 1)
                inst = FakeWhisperModel.instances[0]
                self.assertEqual(inst.path, str(model_path))
                self.assertEqual(inst.device, "cpu")
                self.assertEqual(inst.compute_type, "int8")
                audio_a, kw_a = inst.calls[0]
                self.assertEqual(audio_a, "a.wav")
                self.assertTrue(kw_a["vad_filter"])
                self.assertEqual(kw_a["language"], "en")
                self.assertEqual(kw_a["initial_prompt"], "React Supabase")
                audio_b, kw_b = inst.calls[1]
                self.assertFalse(kw_b["vad_filter"])
                self.assertNotIn("language", kw_b)
                self.assertEqual(kw_b["initial_prompt"], "React Supabase")
                # close releases the model; next call reloads it
                tr.close()
                tr.transcribe("c.wav")
                self.assertEqual(len(FakeWhisperModel.instances), 2)

    def test_transcribe_runtime_error_is_wrapped(self):
        import tempfile
        from unittest import mock
        from core.local_transcriber import LocalTranscriber
        fake_mod, FakeWhisperModel = self._fake_faster_whisper()

        def failing_transcribe(self, audio, **kwargs):
            raise RuntimeError("bad audio")

        FakeWhisperModel.transcribe = failing_transcribe
        with tempfile.TemporaryDirectory() as tmp:
            model_path = Path(tmp) / "tiny"
            model_path.mkdir()
            (model_path / "model.bin").write_bytes(b"weights")
            tr = LocalTranscriber("tiny", models_dir=tmp, device="cpu")
            with mock.patch.dict("sys.modules", {"faster_whisper": fake_mod}):
                with self.assertRaises(Exception) as ctx:
                    tr.transcribe("a.wav")
            self.assertTrue(getattr(ctx.exception, "kind", None))

    def test_maxwell_transcriber_uses_gpu_worker(self):
        import tempfile
        from unittest import mock

        class FakeWorkerClient:
            instances = []

            def __init__(self, data_dir=None):
                self.requests = []
                self.closed = 0
                FakeWorkerClient.instances.append(self)

            def request(self, payload, timeout=300.0):
                self.requests.append(dict(payload))
                if payload.get("cmd") == "load":
                    return {"ok": True, "device": "cuda", "compute_type": "float32"}
                return {"ok": True, "text": "hello gpu", "elapsed": 0.25, "device": "cuda"}

            def close(self):
                self.closed += 1

        with tempfile.TemporaryDirectory() as tmp:
            model_path = Path(tmp) / "tiny"
            model_path.mkdir()
            (model_path / "model.bin").write_bytes(b"weights")
            with mock.patch("core.local_transcriber._use_maxwell_gpu", return_value=True), \
                 mock.patch("core.local_transcriber._MaxwellWorkerClient", FakeWorkerClient), \
                 mock.patch.dict("sys.modules", {"faster_whisper": None}):
                from core.local_transcriber import LocalTranscriber
                tr = LocalTranscriber("tiny", models_dir=tmp)
                text = tr.transcribe(
                    "clip.wav", language="en",
                    options={"vad_filter": False, "initial_prompt": "React"},
                )
                self.assertEqual(text, "hello gpu")
                self.assertEqual(len(FakeWorkerClient.instances), 1)
                worker = FakeWorkerClient.instances[0]
                self.assertEqual(worker.requests[0]["cmd"], "load")
                self.assertEqual(worker.requests[0]["model"], str(model_path))
                req = worker.requests[1]
                self.assertEqual(req["cmd"], "transcribe")
                self.assertEqual(req["audio"], "clip.wav")
                self.assertEqual(req["model"], str(model_path))
                self.assertFalse(req["vad_filter"])
                self.assertEqual(req["language"], "en")
                self.assertEqual(req["initial_prompt"], "React")
                self.assertEqual(tr.transcribe("clip.wav"), "hello gpu")
                self.assertEqual(len(FakeWorkerClient.instances), 1)
                self.assertEqual(len(worker.requests), 3)
                tr.close()
                self.assertGreaterEqual(worker.closed, 1)

    def test_maxwell_worker_error_is_wrapped(self):
        import tempfile
        from unittest import mock

        class FailingWorkerClient:
            def __init__(self, data_dir=None):
                pass

            def request(self, payload, timeout=300.0):
                if payload.get("cmd") == "load":
                    return {"ok": True, "compute_type": "float32"}
                return {"ok": False, "error": "cudaErrorNoKernelImageForDevice"}

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            model_path = Path(tmp) / "tiny"
            model_path.mkdir()
            (model_path / "model.bin").write_bytes(b"weights")
            with mock.patch("core.local_transcriber._use_maxwell_gpu", return_value=True), \
                 mock.patch("core.local_transcriber._MaxwellWorkerClient", FailingWorkerClient):
                from core.local_transcriber import LocalTranscriber
                tr = LocalTranscriber("tiny", models_dir=tmp)
                with self.assertRaises(Exception) as ctx:
                    tr.transcribe("clip.wav")
                self.assertTrue(getattr(ctx.exception, "kind", None))
                self.assertIn("cudaErrorNoKernelImageForDevice", str(ctx.exception))

    def test_maxwell_not_used_when_cpu_requested(self):
        from types import SimpleNamespace
        from unittest import mock
        from core.local_transcriber import _use_maxwell_gpu
        gpu = SimpleNamespace(name="Quadro M5000M", compute_capability="5.2")
        with mock.patch("core.cuda_support.query_nvidia_gpu", return_value=gpu), \
             mock.patch("core.cuda_support.maxwell_runtime_supported_platform", return_value=True), \
             mock.patch("core.cuda_support.maxwell_runtime_installed", return_value=True):
            self.assertFalse(_use_maxwell_gpu("cpu"))
            self.assertTrue(_use_maxwell_gpu(None))
            self.assertTrue(_use_maxwell_gpu("cuda"))

    def test_maxwell_worker_helpers(self):
        from core import maxwell_worker
        from core.cuda_support import parse_worker_output
        self.assertEqual(maxwell_worker.preferred_compute_type(["float32"]), "float32")
        self.assertEqual(
            maxwell_worker.preferred_compute_type(["float32", "float16"]),
            "float16",
        )
        self.assertIsNone(maxwell_worker.preferred_compute_type([]))
        parsed = parse_worker_output("[info] log line\n{\"ok\": true, \"device_count\": 1}\n")
        self.assertEqual(parsed, {"ok": True, "device_count": 1})
        self.assertIsNone(parse_worker_output("not json"))


class TestSpeedTest(unittest.TestCase):
    """Speed test timing, warning and error handling."""

    class FakeTranscriber:
        def __init__(self, fail=False):
            self.fail = fail
            self.loaded = 0
            self.closed = 0
            self.calls = []

        def load(self):
            self.loaded += 1

        def transcribe(self, audio_path, language=None, options=None):
            if self.fail:
                raise RuntimeError("boom")
            self.calls.append((audio_path, language, options))
            return "hello"

        def close(self):
            self.closed += 1

    def test_generate_test_clip_is_five_second_wav(self):
        import tempfile
        import wave
        from core.speed_test import generate_test_clip
        with tempfile.TemporaryDirectory() as tmp:
            clip = generate_test_clip(Path(tmp) / "clip.wav")
            self.assertTrue(Path(clip).is_file())
            with wave.open(clip, "rb") as w:
                self.assertEqual(w.getnchannels(), 1)
                self.assertEqual(w.getframerate(), 16000)
                self.assertEqual(w.getnframes(), 80000)

    def test_fast_result_has_no_warning(self):
        from unittest import mock
        from core.speed_test import run_speed_test
        fake = self.FakeTranscriber()
        with mock.patch("core.speed_test.time.perf_counter", side_effect=[0.0, 2.1]):
            seconds, warning = run_speed_test("small.en", transcriber=fake)
        self.assertAlmostEqual(seconds, 2.1)
        self.assertIsNone(warning)
        self.assertEqual(fake.loaded, 1)
        self.assertEqual(fake.closed, 0)
        self.assertEqual(fake.calls[0][1], "en")

    def test_slow_result_warns_and_suggests_smaller_without_changing_selection(self):
        from unittest import mock
        from core.speed_test import run_speed_test
        fake = self.FakeTranscriber()
        with mock.patch("core.speed_test.time.perf_counter", side_effect=[0.0, 7.5]):
            seconds, warning = run_speed_test("small.en", transcriber=fake)
        self.assertAlmostEqual(seconds, 7.5)
        self.assertIsNotNone(warning)
        self.assertIn("base.en", warning)
        self.assertIn("7.5", warning)
        self.assertIn("5 s", warning)
        self.assertEqual(fake.calls[0][1], "en")

    def test_failure_returns_warning(self):
        from core.speed_test import run_speed_test
        fake = self.FakeTranscriber(fail=True)
        seconds, warning = run_speed_test("small.en", transcriber=fake)
        self.assertIsNone(seconds)
        self.assertIsNotNone(warning)
        self.assertIn("failed", warning.lower())


class TestFallbackLogic(unittest.TestCase):
    """Groq -> local fallback decision."""

    def test_should_fall_back_matrix(self):
        from types import SimpleNamespace
        from core.fallback import should_fall_back, classify_error

        class Err(Exception):
            def __init__(self, kind, message=""):
                super().__init__(message)
                self.kind = kind

        on = SimpleNamespace(fallback_enabled=True)
        off = SimpleNamespace(fallback_enabled=False)
        self.assertTrue(should_fall_back(Err("network", "down"), on, True))
        self.assertTrue(should_fall_back(Err("auth", "bad key"), on, True))
        self.assertTrue(should_fall_back(Err("too_large", "big"), on, True))
        self.assertFalse(should_fall_back(Err("model_missing", "x"), on, True))
        self.assertFalse(should_fall_back(Err("network", "down"), off, True))
        self.assertFalse(should_fall_back(Err("network", "down"), on, False))
        self.assertTrue(should_fall_back("Connection error", on, True))
        self.assertTrue(should_fall_back("401 invalid api key", on, True))
        self.assertTrue(should_fall_back("Request too large: 413", on, True))
        self.assertFalse(should_fall_back("weird local failure", on, True))
        # Missing attribute (old config) uses the safe default (enabled)
        self.assertTrue(should_fall_back("network timeout", AppConfig(), True))
        self.assertEqual(classify_error(Err("too_large")), "too_large")
        self.assertEqual(classify_error(Err("auth")), "auth")


class TestCudaDetection(unittest.TestCase):
    """CUDA detection with mocked nvidia-smi, CTranslate2 and libraries."""

    def _gpu(self, name="Quadro M5000M", total_mb=8192, free_mb=7920, cap="5.2"):
        from core.cuda_support import NvidiaGpu
        return NvidiaGpu(
            name=name, total_vram_mb=total_mb, free_vram_mb=free_mb,
            driver_version="580.0", compute_capability=cap,
        )

    def test_ctranslate2_arch_support_parse(self):
        from unittest.mock import patch
        from core.cuda_support import ctranslate2_supports_arch
        with patch("core.cuda_support.ctranslate2_supported_archs", return_value=({53, 60, 61, 70, 75, 80, 86}, {86})):
            self.assertFalse(ctranslate2_supports_arch("5.2"))
            self.assertTrue(ctranslate2_supports_arch("6.0"))
            self.assertTrue(ctranslate2_supports_arch("8.6"))
            self.assertIsNone(ctranslate2_supports_arch(""))

    def test_gpu_present_recommends_large_model(self):
        from unittest.mock import patch
        from core.models import detect_hardware, reset_hardware_cache, recommend_model
        gpu = self._gpu(name="RTX 3060", total_mb=8192, free_mb=7500, cap="8.6")
        with patch("core.cuda_support.query_nvidia_gpu", return_value=gpu), \
             patch("core.cuda_support.configure_cuda_libraries", return_value=[]), \
             patch("core.cuda_support.ctranslate2_cuda_info", return_value=(True, "ok", ["float16", "int8_float16"])), \
             patch("core.cuda_support.ctranslate2_supports_arch", return_value=True), \
             patch("core.cuda_support.cuda_libraries_ready", return_value=True), \
             patch("core.cuda_support.cuda_runtime_check", return_value=(True, "ok")):
            reset_hardware_cache()
            hw = detect_hardware(timeout_s=1)
            self.assertTrue(hw.cuda_available)
            self.assertTrue(hw.gpu_present)
            self.assertEqual(hw.gpu_name, "RTX 3060")
            self.assertEqual(hw.cuda_vram_gb, 8.0)
            self.assertIn("Working CUDA GPU verified", hw.reason)
            rec = recommend_model(hw, language="en", output_style="native")
            self.assertEqual(rec.model_name, "large-v3-turbo")
            self.assertEqual(rec.upgrade, "large-v3")

    def test_gpu_absent_uses_cpu(self):
        from unittest.mock import patch
        from core.models import detect_hardware, reset_hardware_cache, recommend_model, CPU_ONLY_REASON
        with patch("core.cuda_support.query_nvidia_gpu", return_value=None), \
             patch("core.cuda_support.configure_cuda_libraries", return_value=[]):
            reset_hardware_cache()
            hw = detect_hardware(timeout_s=1)
            self.assertFalse(hw.cuda_available)
            self.assertFalse(hw.gpu_present)
            self.assertEqual(hw.cuda_vram_gb, 0.0)
            self.assertIn("No working CUDA GPU", hw.reason)
            self.assertEqual(hw.reason, CPU_ONLY_REASON)
            rec = recommend_model(hw, language="en", output_style="native")
            self.assertEqual(rec.model_name, "small.en")

    def test_missing_cuda_libraries_reports_reason(self):
        from unittest.mock import patch
        from core.models import detect_hardware, reset_hardware_cache, recommend_model
        gpu = self._gpu(name="RTX 4070", total_mb=12288, free_mb=11000, cap="8.9")
        with patch("core.cuda_support.query_nvidia_gpu", return_value=gpu), \
             patch("core.cuda_support.configure_cuda_libraries", return_value=[]), \
             patch("core.cuda_support.ctranslate2_cuda_info", return_value=(True, "ok", ["float16"])), \
             patch("core.cuda_support.ctranslate2_supports_arch", return_value=True), \
             patch("core.cuda_support.cuda_libraries_ready", return_value=False):
            reset_hardware_cache()
            hw = detect_hardware(timeout_s=1)
            self.assertFalse(hw.cuda_available)
            self.assertTrue(hw.gpu_present)
            self.assertEqual(hw.gpu_name, "RTX 4070")
            self.assertIn("cuBLAS", hw.reason)
            self.assertIn("cuDNN", hw.reason)
            self.assertIn("Using CPU", hw.reason)
            rec = recommend_model(hw, language="en", output_style="native")
            self.assertEqual(rec.model_name, "base.en")
            self.assertIn("cannot be used", rec.reason)

    def test_needs_maxwell_runtime_detection(self):
        from types import SimpleNamespace
        from core.cuda_support import needs_maxwell_runtime
        self.assertTrue(needs_maxwell_runtime(SimpleNamespace(compute_capability="5.2")))
        self.assertTrue(needs_maxwell_runtime(SimpleNamespace(compute_capability="5.0")))
        self.assertFalse(needs_maxwell_runtime(SimpleNamespace(compute_capability="5.3")))
        self.assertFalse(needs_maxwell_runtime(SimpleNamespace(compute_capability="8.6")))
        self.assertFalse(needs_maxwell_runtime(None))

    def test_maxwell_without_runtime_reports_install_reason(self):
        from unittest.mock import patch
        from core.models import detect_hardware, reset_hardware_cache, recommend_model
        gpu = self._gpu(name="Quadro M5000M", total_mb=8192, free_mb=7920, cap="5.2")
        with patch("core.cuda_support.query_nvidia_gpu", return_value=gpu), \
             patch("core.cuda_support.configure_cuda_libraries", return_value=[]), \
             patch("core.cuda_support.maxwell_runtime_supported_platform", return_value=True), \
             patch("core.cuda_support.maxwell_runtime_installed", return_value=False):
            reset_hardware_cache()
            hw = detect_hardware(timeout_s=1)
            self.assertFalse(hw.cuda_available)
            self.assertTrue(hw.gpu_present)
            self.assertEqual(hw.cuda_compute_capability, "5.2")
            self.assertIn("5.2", hw.reason)
            self.assertIn("GPU speech engine", hw.reason)
            self.assertIn("not installed", hw.reason)
            self.assertIn("Using CPU", hw.reason)
            rec = recommend_model(hw, language="en", output_style="native")
            self.assertEqual(rec.model_name, "base.en")
            self.assertIn("cannot be used", rec.reason)

    def test_maxwell_with_runtime_uses_cuda_and_recommends_turbo(self):
        from unittest.mock import patch
        from core.models import detect_hardware, reset_hardware_cache, recommend_model
        gpu = self._gpu(name="Quadro M5000M", total_mb=8192, free_mb=7920, cap="5.2")
        probe = {"ok": True, "version": "4.8.0", "compute_types": ["float32"], "device_count": 1}
        with patch("core.cuda_support.query_nvidia_gpu", return_value=gpu), \
             patch("core.cuda_support.configure_cuda_libraries", return_value=[]), \
             patch("core.cuda_support.maxwell_runtime_supported_platform", return_value=True), \
             patch("core.cuda_support.maxwell_runtime_installed", return_value=True), \
             patch("core.cuda_support.run_maxwell_worker_probe", return_value=(True, probe)):
            reset_hardware_cache()
            hw = detect_hardware(timeout_s=1)
            self.assertTrue(hw.cuda_available)
            self.assertEqual(hw.cuda_vram_gb, 8.0)
            self.assertEqual(hw.cuda_compute_type, "float32")
            self.assertIn("Working CUDA GPU verified", hw.reason)
            rec = recommend_model(hw, language="en", output_style="native")
            self.assertEqual(rec.model_name, "large-v3-turbo")
            self.assertIsNone(rec.upgrade)
            self.assertIn("Quadro M5000M", rec.reason)

    def test_maxwell_runtime_failed_check_reports_reason(self):
        from unittest.mock import patch
        from core.models import detect_hardware, reset_hardware_cache
        gpu = self._gpu(name="Quadro M5000M", total_mb=8192, free_mb=7920, cap="5.2")
        with patch("core.cuda_support.query_nvidia_gpu", return_value=gpu), \
             patch("core.cuda_support.configure_cuda_libraries", return_value=[]), \
             patch("core.cuda_support.maxwell_runtime_supported_platform", return_value=True), \
             patch("core.cuda_support.maxwell_runtime_installed", return_value=True), \
             patch("core.cuda_support.run_maxwell_worker_probe", return_value=(False, {"ok": False, "error": "cudaErrorNoKernelImageForDevice"})):
            reset_hardware_cache()
            hw = detect_hardware(timeout_s=1)
            self.assertFalse(hw.cuda_available)
            self.assertIn("GPU speech engine check failed", hw.reason)
            self.assertIn("cudaErrorNoKernelImageForDevice", hw.reason)

    def test_maxwell_on_unsupported_platform_reports_reason(self):
        from unittest.mock import patch
        from core.models import detect_hardware, reset_hardware_cache
        gpu = self._gpu(name="Quadro M5000M", total_mb=8192, free_mb=7920, cap="5.2")
        with patch("core.cuda_support.query_nvidia_gpu", return_value=gpu), \
             patch("core.cuda_support.configure_cuda_libraries", return_value=[]), \
             patch("core.cuda_support.maxwell_runtime_supported_platform", return_value=False):
            reset_hardware_cache()
            hw = detect_hardware(timeout_s=1)
            self.assertFalse(hw.cuda_available)
            self.assertIn("Linux x86_64", hw.reason)
            self.assertIn("Using CPU", hw.reason)


class TestEngineInstaller(unittest.TestCase):
    """Automatic faster-whisper installer with mocked commands and imports."""

    def _installer(self, tmp, runner, probe, writable=True, gpu=None, cuda_ready=None, configure_cuda=None):
        from core.engine_installer import EngineInstaller
        return EngineInstaller(
            python="py",
            runner=runner,
            probe=probe,
            data_dir=Path(tmp) / "data",
            current_env_writable=writable,
            timeout=5,
            gpu_query=(lambda: gpu) if gpu is not None or cuda_ready is None else (lambda: None),
            cuda_libs_ready=cuda_ready or (lambda: True),
            configure_cuda=configure_cuda or (lambda: None),
        )

    def test_already_installed_skips_pip(self):
        import tempfile
        calls = []

        def runner(args, timeout):
            calls.append(args)
            return (1, "must not run")

        with tempfile.TemporaryDirectory() as tmp:
            inst = self._installer(tmp, runner, lambda: True)
            result = inst.install()
            self.assertTrue(result.ok)
            self.assertEqual(result.state, "installed")
            self.assertEqual(result.strategy, "already")
            self.assertEqual(calls, [])
            self.assertIn("Speech engine ready", result.message)

    def test_install_success_in_app_environment(self):
        import tempfile
        installed = {"ok": False}
        calls = []

        def runner(args, timeout):
            calls.append(args)
            if args[1:] == ["-m", "pip", "--version"]:
                return (0, "pip 26")
            if "install" in args:
                installed["ok"] = True
                return (0, "Successfully installed faster-whisper")
            return (1, "unexpected")

        with tempfile.TemporaryDirectory() as tmp:
            inst = self._installer(tmp, runner, lambda: installed["ok"])
            statuses = []
            result = inst.install(statuses.append)
            self.assertTrue(result.ok)
            self.assertEqual(result.state, "installed")
            self.assertEqual(result.strategy, "app_env")
            self.assertIn("Installing speech engine...", statuses)
            install_args = [a for a in calls if "install" in a][0]
            self.assertEqual(install_args[0], "py")
            self.assertIn("faster-whisper", install_args)
            self.assertNotIn("--target", install_args)
            self.assertFalse(any("nvidia-" in a for a in install_args))

    def test_fallback_to_user_folder_when_env_not_writable(self):
        import tempfile
        import sys
        installed = {"ok": False}
        calls = []

        def runner(args, timeout):
            calls.append(args)
            if args[1:] == ["-m", "pip", "--version"]:
                return (0, "pip 26")
            if "--target" in args:
                target = Path(args[args.index("--target") + 1])
                target.mkdir(parents=True, exist_ok=True)
                (target / "marker.py").write_text("# fake package", encoding="utf-8")
                installed["ok"] = True
                return (0, "Successfully installed faster-whisper")
            return (1, "unexpected")

        with tempfile.TemporaryDirectory() as tmp:
            inst = self._installer(tmp, runner, lambda: installed["ok"], writable=False)
            result = inst.install()
            self.assertTrue(result.ok)
            self.assertEqual(result.strategy, "user_folder")
            self.assertIn("user folder", result.message)
            self.assertTrue(Path(result.location).is_dir())
            from core.engine_installer import _read_recorded_paths, configure_sys_path
            self.assertIn(str(Path(result.location)), _read_recorded_paths(inst.data_dir))
            configure_sys_path(inst.data_dir)
            self.assertIn(str(result.location), sys.path)
            try:
                sys.path.remove(str(result.location))
            except ValueError:
                pass

    def test_failure_then_retry_success(self):
        import tempfile
        state = {"ok": False, "fail": True}

        def runner(args, timeout):
            if args[1:] == ["-m", "pip", "--version"]:
                return (0, "pip 26")
            if "install" in args:
                if state["fail"]:
                    return (1, "ERROR: Could not find a version that satisfies the requirement faster-whisper (connection timeout)")
                state["ok"] = True
                return (0, "Successfully installed faster-whisper")
            return (1, "unexpected")

        with tempfile.TemporaryDirectory() as tmp:
            inst = self._installer(tmp, runner, lambda: state["ok"])
            first = inst.install()
            self.assertFalse(first.ok)
            self.assertEqual(first.state, "error")
            self.assertIn("internet", first.message.lower())
            state["fail"] = False
            second = inst.install()
            self.assertTrue(second.ok)
            self.assertEqual(second.state, "installed")

    def test_partial_install_reports_restart_or_retry(self):
        import tempfile

        def runner(args, timeout):
            if args[1:] == ["-m", "pip", "--version"]:
                return (0, "pip 26")
            if args[1:3] == ["-m", "venv"]:
                return (1, "venv failed")
            if "install" in args:
                if "--target" in args:
                    target = Path(args[args.index("--target") + 1])
                    target.mkdir(parents=True, exist_ok=True)
                return (0, "Successfully installed faster-whisper")
            return (1, "unexpected")

        with tempfile.TemporaryDirectory() as tmp:
            inst = self._installer(tmp, runner, lambda: False)
            result = inst.install()
            self.assertFalse(result.ok)
            self.assertEqual(result.state, "error")
            self.assertTrue(result.needs_restart)
            self.assertIn("Restart", result.message)
            self.assertIn("try again", result.message.lower())

    def test_gpu_present_installs_cuda_libraries(self):
        import tempfile
        from types import SimpleNamespace
        gpu = SimpleNamespace(name="GeForce RTX 3060", compute_capability="8.6")
        installed = {"ok": False}
        libs = {"ready": False}
        configure_calls = {"count": 0}
        calls = []

        def runner(args, timeout):
            calls.append(args)
            if args[1:] == ["-m", "pip", "--version"]:
                return (0, "pip 26")
            if "install" in args:
                installed["ok"] = True
                libs["ready"] = True
                return (0, "Successfully installed")
            return (1, "unexpected")

        def configure():
            configure_calls["count"] += 1

        with tempfile.TemporaryDirectory() as tmp:
            inst = self._installer(
                tmp, runner, lambda: installed["ok"],
                gpu=gpu, cuda_ready=lambda: libs["ready"], configure_cuda=configure,
            )
            # Force the fake GPU into this installer (helper uses None for no-GPU tests)
            inst._gpu_query = lambda: gpu
            result = inst.install()
            self.assertTrue(result.ok)
            self.assertEqual(result.strategy, "app_env")
            install_args = [a for a in calls if "install" in a][0]
            self.assertIn("nvidia-cublas-cu12", install_args)
            self.assertIn("nvidia-cudnn-cu12", install_args)
            self.assertGreater(configure_calls["count"], 0)

    def test_existing_engine_installs_missing_gpu_libraries(self):
        import tempfile
        from types import SimpleNamespace
        gpu = SimpleNamespace(name="RTX 4070", compute_capability="8.9")
        libs = {"ready": False}
        calls = []

        def runner(args, timeout):
            calls.append(args)
            if args[1:] == ["-m", "pip", "--version"]:
                return (0, "pip 26")
            if "install" in args:
                libs["ready"] = True
                return (0, "Successfully installed nvidia-cublas-cu12 nvidia-cudnn-cu12")
            return (1, "unexpected")

        with tempfile.TemporaryDirectory() as tmp:
            inst = self._installer(
                tmp, runner, lambda: True,
                gpu=gpu, cuda_ready=lambda: libs["ready"],
            )
            inst._gpu_query = lambda: gpu
            statuses = []
            result = inst.install(statuses.append)
            self.assertTrue(result.ok)
            self.assertNotEqual(result.strategy, "already")
            install_args = [a for a in calls if "install" in a][0]
            self.assertIn("nvidia-cublas-cu12", install_args)
            self.assertIn("nvidia-cudnn-cu12", install_args)
            self.assertIn("Installing GPU libraries...", statuses)

    def test_missing_pip_creates_private_venv(self):
        import tempfile
        import sys
        installed = {"ok": False}

        def runner(args, timeout):
            if args[1:] == ["-m", "pip", "--version"]:
                return (1, "No module named pip")
            if args[1:3] == ["-m", "venv"]:
                venv_dir = Path(args[3])
                py = venv_dir / "bin" / "python3"
                py.parent.mkdir(parents=True, exist_ok=True)
                py.write_text("#!/bin/sh\n", encoding="utf-8")
                site = venv_dir / "lib" / "python3.12" / "site-packages"
                site.mkdir(parents=True, exist_ok=True)
                return (0, "")
            if "install" in args and "pip" in args:
                installed["ok"] = True
                return (0, "Successfully installed faster-whisper")
            return (1, "unexpected")

        with tempfile.TemporaryDirectory() as tmp:
            inst = self._installer(tmp, runner, lambda: installed["ok"], writable=False)
            result = inst.install()
            self.assertTrue(result.ok)
            self.assertEqual(result.strategy, "private_venv")
            self.assertIn("private environment", result.message)
            self.assertIn(result.location, sys.path)
            try:
                sys.path.remove(result.location)
            except ValueError:
                pass

    def _maxwell_harness(self, tmp, download_hook=None):
        import io
        import tarfile
        from types import SimpleNamespace
        from unittest.mock import patch
        from core import cuda_support
        gpu = SimpleNamespace(name="Quadro M5000M", compute_capability="5.2")
        calls = []

        def download(url, dest):
            calls.append(("download", url))
            dest = Path(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if download_hook is not None:
                download_hook(url, dest, calls)
                return
            if "python-build-standalone" in url:
                with tarfile.open(dest, "w:gz") as tar:
                    info = tarfile.TarInfo("python/bin/python3.12")
                    info.size = 0
                    info.mode = 0o755
                    tar.addfile(info, io.BytesIO(b""))
            else:
                dest.write_bytes(b"fake-conda")

        def runner(args, timeout):
            calls.append(list(args))
            if args[1:] == ["-m", "pip", "--version"]:
                return (0, "pip 26")
            if args[1:3] == ["-m", "venv"]:
                venv_dir = Path(args[3])
                py = venv_dir / "bin" / "python3"
                py.parent.mkdir(parents=True, exist_ok=True)
                py.write_text("#!/bin/sh\n", encoding="utf-8")
                site = venv_dir / "lib" / "python3.12" / "site-packages"
                (site / "ctranslate2.libs").mkdir(parents=True, exist_ok=True)
                (site / "ctranslate2").mkdir(exist_ok=True)
                (site / "faster_whisper").mkdir(exist_ok=True)
                return (0, "")
            if "install" in args:
                return (0, "Successfully installed")
            if "--probe" in args:
                return (0, "[info] log\n{\"ok\": true, \"version\": \"4.8.0\", \"compute_types\": [\"float32\"], \"device_count\": 1}")
            return (1, "unexpected")

        def extract(archive, dest):
            lib_dir = Path(dest) / "lib"
            lib_dir.mkdir(parents=True, exist_ok=True)
            if "openblas" in Path(archive).name:
                (lib_dir / "libopenblasp-r0.3.34.so").write_bytes(b"openblas")
            else:
                (lib_dir / "libgfortran.so.5.0.0").write_bytes(b"gfortran")

        return gpu, calls, download, runner, extract, patch, cuda_support

    def test_maxwell_install_runs_private_runtime(self):
        import tempfile
        from core.engine_installer import EngineInstaller
        from core import cuda_support
        with tempfile.TemporaryDirectory() as tmp:
            gpu, calls, download, runner, extract, patch, cuda_support = self._maxwell_harness(tmp)
            statuses = []
            with patch("core.cuda_support.maxwell_runtime_supported_platform", return_value=True), \
                 patch("core.engine_installer._extract_conda_archive", side_effect=extract):
                inst = EngineInstaller(
                    python="py", runner=runner, probe=lambda: False,
                    data_dir=Path(tmp) / "data", timeout=5,
                    gpu_query=lambda: gpu, download=download,
                )
                result = inst.install(statuses.append)
                self.assertTrue(result.ok, result.error)
                self.assertEqual(result.state, "installed")
                self.assertEqual(result.strategy, "maxwell_venv")
                self.assertIn("GPU speech engine ready", result.message)
                for text in (
                    "Installing GPU speech engine...",
                    "Downloading Python 3.12 runtime...",
                    "Installing GPU speech engine packages...",
                    "Installing Maxwell CUDA engine...",
                    "Installing GPU math library...",
                    "GPU speech engine ready.",
                ):
                    self.assertIn(text, statuses)
                install_calls = [c for c in calls if isinstance(c, list) and "install" in c]
                self.assertTrue(any("nvidia-cudnn-cu12<9.11" in c for c in install_calls))
                self.assertTrue(any("nvidia-cublas-cu12" in c for c in install_calls))
                self.assertTrue(any(any("ctranslate2-4.8.0-cp312" in str(a) for a in c) for c in install_calls))
                self.assertTrue(any(c[0] == "download" and "libopenblas" in c[1] for c in calls if isinstance(c, tuple)))
                marker = cuda_support.maxwell_marker_file(inst.data_dir)
                self.assertTrue(marker.is_file())
                self.assertTrue(cuda_support.maxwell_runtime_installed(inst.data_dir))
                from core.engine_installer import MAXWELL_OPENBLAS_SONAME
                site = cuda_support.maxwell_site_packages(cuda_support.maxwell_venv_dir(inst.data_dir))
                self.assertTrue((site / "ctranslate2.libs" / MAXWELL_OPENBLAS_SONAME).is_file())
                again = inst.install(statuses.append)
                self.assertTrue(again.ok)
                self.assertEqual(again.strategy, "already")

    def test_maxwell_install_offline_error_then_retry(self):
        import tempfile
        from core.engine_installer import EngineInstaller
        with tempfile.TemporaryDirectory() as tmp:
            state = {"fail": True}

            def hook(url, dest, calls):
                if "python-build-standalone" in url and state["fail"]:
                    raise OSError("Network is unreachable")
                if "python-build-standalone" in url:
                    import io, tarfile
                    with tarfile.open(dest, "w:gz") as tar:
                        info = tarfile.TarInfo("python/bin/python3.12")
                        info.size = 0
                        info.mode = 0o755
                        tar.addfile(info, io.BytesIO(b""))
                else:
                    dest.write_bytes(b"fake-conda")

            gpu, calls, download, runner, extract, patch, cuda_support = self._maxwell_harness(tmp, download_hook=hook)
            with patch("core.cuda_support.maxwell_runtime_supported_platform", return_value=True), \
                 patch("core.engine_installer._extract_conda_archive", side_effect=extract):
                inst = EngineInstaller(
                    python="py", runner=runner, probe=lambda: False,
                    data_dir=Path(tmp) / "data", timeout=5,
                    gpu_query=lambda: gpu, download=download,
                )
                first = inst.install()
                self.assertFalse(first.ok)
                self.assertEqual(first.state, "error")
                self.assertIn("internet", first.message.lower())
                state["fail"] = False
                second = inst.install()
                self.assertTrue(second.ok, second.error)
                self.assertEqual(second.strategy, "maxwell_venv")

    def test_maxwell_install_probe_failure_returns_error(self):
        import tempfile
        from core.engine_installer import EngineInstaller
        with tempfile.TemporaryDirectory() as tmp:
            gpu, calls, download, runner, extract, patch, cuda_support = self._maxwell_harness(tmp)

            def bad_runner(args, timeout):
                if "--probe" in args:
                    calls.append(list(args))
                    return (0, '{"ok": false, "error": "cudaErrorNoKernelImageForDevice"}')
                return runner(args, timeout)

            with patch("core.cuda_support.maxwell_runtime_supported_platform", return_value=True), \
                 patch("core.engine_installer._extract_conda_archive", side_effect=extract):
                inst = EngineInstaller(
                    python="py", runner=bad_runner, probe=lambda: False,
                    data_dir=Path(tmp) / "data", timeout=5,
                    gpu_query=lambda: gpu, download=download,
                )
                result = inst.install()
                self.assertFalse(result.ok)
                self.assertEqual(result.state, "error")
                self.assertIn("Try again", result.message)
                self.assertIn("cudaErrorNoKernelImageForDevice", result.error)
                self.assertFalse(cuda_support.maxwell_marker_file(inst.data_dir).is_file())


class TestOfflineAppImport(unittest.TestCase):
    """The app still imports and starts with Groq when faster-whisper is absent."""

    def test_app_imports_without_faster_whisper(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parent.parent
        code = (
            "import sys;"
            "sys.modules['faster_whisper'] = None;"
            "sys.modules['huggingface_hub'] = None;"
            f"sys.path.insert(0, {str(root)!r});"
            "import app;"
            "import core.local_transcriber, core.download_manager, core.fallback, core.models, core.speed_test;"
            "print('app-ok')"
        )
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(root), env=env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("app-ok", proc.stdout)


def _fake_transcriber_module(transcriber):
    """Build a stand-in for core.transcriber (created on branch ff/t01)."""
    import sys
    import types

    class TranscriptionError(Exception):
        def __init__(self, message="", kind="unknown"):
            super().__init__(message)
            self.kind = kind

    mod = types.ModuleType("core.transcriber")
    mod.TranscriptionError = TranscriptionError
    mod.Transcriber = object
    mod.create_transcriber = lambda config: transcriber
    sys.modules["core.transcriber"] = mod
    return mod, TranscriptionError


def _write_synthetic_wav(path, segments, sample_rate=16000, seed=7):
    """Write a 16 kHz mono int16 WAV from [(seconds, kind)] where kind is 'tone'/'noise'/'silence'."""
    import numpy as np
    from scipy.io import wavfile

    rng = np.random.default_rng(seed)
    parts = []
    for seconds, kind in segments:
        n = int(seconds * sample_rate)
        if kind == "silence":
            parts.append(np.zeros(n, dtype=np.int16))
        elif kind == "noise":
            parts.append(rng.integers(-8000, 8000, n, dtype=np.int16))
        else:
            t = np.arange(n, dtype=np.float32) / sample_rate
            parts.append((np.sin(2 * np.pi * 220 * t) * 8000).astype(np.int16))
    data = np.concatenate(parts) if parts else np.zeros(0, dtype=np.int16)
    wavfile.write(str(path), sample_rate, data)
    return data


class TestRecordingStoreAndRecorderStreaming(unittest.TestCase):
    """Phase 2: stream to disk, keep on failure, retry cleanup, retention, permissions."""

    @classmethod
    def setUpClass(cls):
        import sys
        from PyQt6.QtWidgets import QApplication
        if QApplication.instance() is None:
            cls._qapp = QApplication(sys.argv)

    def setUp(self):
        import tempfile
        from core import recording_store
        self.tmp = tempfile.TemporaryDirectory()
        self._old_xdg = os.environ.get("XDG_CACHE_HOME")
        os.environ["XDG_CACHE_HOME"] = self.tmp.name
        recording_store.reset_session_state()

    def tearDown(self):
        from core import recording_store
        recording_store.reset_session_state()
        if self._old_xdg is None:
            os.environ.pop("XDG_CACHE_HOME", None)
        else:
            os.environ["XDG_CACHE_HOME"] = self._old_xdg
        self.tmp.cleanup()

    def test_recorder_streams_to_disk_with_permissions(self):
        import stat
        import wave
        import numpy as np
        from core import recording_store
        from core.recorder import AudioRecorder

        target = recording_store.last_recording_path()
        self.assertTrue(str(target).endswith(os.path.join("freeflow", "last_recording.wav")))

        recorder = AudioRecorder()
        recorder._target_path = str(target)
        recorder._writer = recorder._open_writer(recorder._target_path)
        recorder._is_recording = True
        levels = []
        recorder.audio_level.connect(lambda lv: levels.append(lv))

        frame = np.full((160, 1), 0.25, dtype=np.float32)
        recorder._audio_callback(frame, 160, None, None)
        recorder._audio_callback(frame, 160, None, None)

        # Simulate a crash: no stop() call. The WAV header must already be valid.
        self.assertTrue(recording_store.has_recording())
        with wave.open(str(target), "rb") as wav:
            self.assertEqual(wav.getframerate(), 16000)
            self.assertEqual(wav.getnchannels(), 1)
            self.assertEqual(wav.getnframes(), 320)
        self.assertTrue(levels and levels[0] > 0.0)

        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(target.parent).st_mode), 0o700)
        recorder._writer.close()
        recorder._writer = None
        recorder._is_recording = False

    def test_failed_transcription_keeps_file_then_retry_cleans_up(self):
        import sys
        from unittest.mock import patch
        from core import recording_store
        from core.config import AppConfig
        from core.retranscribe import transcribe_saved_recording

        path = recording_store.last_recording_path()
        _write_synthetic_wav(path, [(0.4, "tone")])
        self.assertTrue(recording_store.has_recording())

        class FailsOnce:
            def __init__(self):
                self.calls = 0

            def transcribe(self, audio_path, language=None, options=None):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("network down")
                return "hello from retry"

        fake = FailsOnce()
        mod, _ = _fake_transcriber_module(fake)
        try:
            with patch.dict(sys.modules, {"core.transcriber": mod}):
                cfg = AppConfig(groq_api_key="", format_text=False)
                with self.assertRaises(RuntimeError):
                    transcribe_saved_recording(str(path), cfg)
                self.assertTrue(path.is_file(), "saved recording must survive a failed transcription")
                self.assertTrue(recording_store.has_recording())

                text = transcribe_saved_recording(str(path), cfg)
                self.assertEqual(text, "hello from retry")
                self.assertTrue(path.is_file(), "file is unmarked until mark_success runs")
                self.assertTrue(recording_store.mark_success())
                self.assertFalse(path.exists())
                self.assertFalse(recording_store.has_recording())
        finally:
            sys.modules.pop("core.transcriber", None)

    def test_retention_deletes_old_keeps_fresh_and_protected(self):
        import time
        from core import recording_store

        path = recording_store.last_recording_path()
        _write_synthetic_wav(path, [(0.4, "tone")])

        # Fresh file is kept
        self.assertFalse(recording_store.cleanup_old(24))
        self.assertTrue(path.is_file())

        # Old file is deleted
        old_time = time.time() - 48 * 3600
        os.utime(path, (old_time, old_time))
        self.assertTrue(recording_store.cleanup_old(24))
        self.assertFalse(path.exists())

        # A file whose transcription succeeded in this session is protected until marked
        _write_synthetic_wav(path, [(0.4, "tone")])
        os.utime(path, (old_time, old_time))
        recording_store.note_transcription_success(path)
        self.assertFalse(recording_store.cleanup_old(24))
        self.assertTrue(path.is_file())
        recording_store.mark_success()
        self.assertFalse(path.exists())

    def test_messages_and_no_saved_recording(self):
        from core import recording_store
        self.assertEqual(recording_store.saved_retry_message(), "Saved. Alt+Shift+R to retry")
        self.assertEqual(recording_store.saved_retry_message("Ctrl+Shift+R"), "Saved. Ctrl+Shift+R to retry")
        self.assertEqual(recording_store.no_recording_message(), "No saved recording")
        self.assertFalse(recording_store.has_recording())
        self.assertEqual(recording_store.recording_duration(), 0.0)


class TestGroqChunker(unittest.TestCase):
    """Phase 2: FLAC encoding, silence splitting with overlap, ordered transcription, too_large."""

    def test_split_synthetic_buffer_stable_ordered_with_overlap(self):
        import tempfile
        from core.chunker import compute_chunk_slices, find_silences, split_audio_buffer

        segments = [(0.4, "tone"), (0.3, "silence")] * 4 + [(0.4, "tone")]
        sr = 16000
        with tempfile.TemporaryDirectory() as tmp:
            data = _write_synthetic_wav(os.path.join(tmp, "split.wav"), segments, sr)
        self.assertGreater(len(data), 0)

        silences = find_silences(data, sr)
        self.assertGreaterEqual(len(silences), 3)

        slices_a = compute_chunk_slices(data, sr, max_chunk_seconds=0.8, overlap_seconds=0.2)
        slices_b = compute_chunk_slices(data, sr, max_chunk_seconds=0.8, overlap_seconds=0.2)
        self.assertEqual(slices_a, slices_b, "split boundaries must be deterministic")
        self.assertGreaterEqual(len(slices_a), 3)
        self.assertEqual(slices_a[0][0], 0)
        self.assertEqual(slices_a[-1][1], len(data))
        overlap_samples = int(0.2 * sr)
        for i in range(len(slices_a) - 1):
            self.assertLess(slices_a[i][0], slices_a[i + 1][0], "chunk order must be stable")
            self.assertGreaterEqual(slices_a[i][1] - slices_a[i + 1][0], overlap_samples,
                                    "adjacent chunks must overlap")
        chunks = split_audio_buffer(data, sr, max_chunk_seconds=0.8, overlap_seconds=0.2)
        self.assertEqual(len(chunks), len(slices_a))
        self.assertTrue(all(len(c) > 0 for c in chunks))

    def test_chunked_transcription_order_and_cleanup(self):
        from core.chunker import transcribe_audio

        with self._tmpdir() as tmp:
            path = os.path.join(tmp, "long.wav")
            _write_synthetic_wav(path, [(1.2, "noise"), (0.3, "silence"), (1.2, "noise"), (0.3, "silence")])

            class FakeTranscriber:
                def __init__(self):
                    self.paths = []

                def transcribe(self, audio_path, language=None, options=None):
                    self.paths.append(audio_path)
                    return f"part-{len(self.paths) - 1}"

            fake = FakeTranscriber()
            text = transcribe_audio(path, fake, use_chunks=True, max_bytes=60000)
            self.assertGreaterEqual(len(fake.paths), 2, "large file should be split into chunks")
            expected = " ".join(f"part-{i}" for i in range(len(fake.paths)))
            self.assertEqual(text, expected)
            for chunk_path in fake.paths:
                self.assertFalse(os.path.exists(chunk_path), "temporary chunk files must be cleaned up")
            self.assertTrue(os.path.isfile(path), "original recording must be kept")

    def test_too_large_raises_typed_error(self):
        import sys
        from unittest.mock import patch
        from core.chunker import prepare_upload_files

        mod, TranscriptionError = _fake_transcriber_module(None)
        with self._tmpdir() as tmp:
            path = os.path.join(tmp, "toobig.wav")
            _write_synthetic_wav(path, [(0.5, "noise")])
            try:
                with patch.dict(sys.modules, {"core.transcriber": mod}):
                    with self.assertRaises(TranscriptionError) as ctx:
                        prepare_upload_files(path, max_bytes=200)
                    self.assertEqual(ctx.exception.kind, "too_large")
                    self.assertIn("too large", str(ctx.exception).lower())
            finally:
                sys.modules.pop("core.transcriber", None)

    def _tmpdir(self):
        import tempfile
        self._td = tempfile.TemporaryDirectory()
        return self._td


class TestRetranscribeHotkey(unittest.TestCase):
    """Phase 2: configurable retranscribe hotkey, validation and clash refusal."""

    @classmethod
    def setUpClass(cls):
        import sys
        from PyQt6.QtWidgets import QApplication
        if QApplication.instance() is None:
            cls._qapp = QApplication(sys.argv)

    def test_retranscribe_hotkey_registered_and_emits(self):
        from core.hotkey import HotkeyListener, parse_hotkey_combo, format_hotkey_combo
        from core.config import AppConfig

        cfg = AppConfig()
        listener = HotkeyListener(cfg)
        self.assertTrue(listener.retranscribe_enabled)
        self.assertEqual(listener.retranscribe_combo, "alt+shift+r")
        self.assertEqual(listener.retranscribe_modifiers, ["alt", "shift"])
        self.assertEqual(listener.retranscribe_key, "r")
        self.assertEqual(format_hotkey_combo("alt+shift+r"), "Alt+Shift+R")
        self.assertEqual(parse_hotkey_combo("alt+shift+r"), (["alt", "shift"], "r"))

        hits = []
        listener.retranscribe_requested.connect(lambda: hits.append(True))
        self.assertFalse(listener._maybe_emit_retranscribe("r", True, {"alt"}))
        self.assertEqual(hits, [])
        self.assertTrue(listener._maybe_emit_retranscribe("r", True, {"alt", "shift"}))
        self.assertEqual(hits, [True])

    def test_retranscribe_clash_with_main_refused(self):
        import types
        from core.hotkey import HotkeyListener, validate_retranscribe_hotkey
        from core.config import AppConfig

        cfg = AppConfig()
        setattr(cfg, "retranscribe_hotkey", "alt+r")
        ok, reason = validate_retranscribe_hotkey(cfg)
        self.assertFalse(ok)
        self.assertIn("main recording hotkey", reason)

        listener = HotkeyListener(cfg)
        self.assertFalse(listener.retranscribe_enabled)
        hits = []
        listener.retranscribe_requested.connect(lambda: hits.append(True))
        self.assertFalse(listener._maybe_emit_retranscribe("r", True, {"alt", "shift"}))
        self.assertEqual(hits, [])

        # Common KDE shortcut is refused too
        kde_cfg = types.SimpleNamespace(
            hotkey_modifier="KEY_LEFTALT", hotkey_key="KEY_R", retranscribe_hotkey="alt+f2"
        )
        ok_kde, reason_kde = validate_retranscribe_hotkey(kde_cfg)
        self.assertFalse(ok_kde)
        self.assertIn("desktop shortcut", reason_kde)

        # A custom valid combo is accepted
        custom_cfg = types.SimpleNamespace(
            hotkey_modifier="KEY_LEFTALT", hotkey_key="KEY_R", retranscribe_hotkey="ctrl+shift+r"
        )
        ok_custom, _ = validate_retranscribe_hotkey(custom_cfg)
        self.assertTrue(ok_custom)


class TestRomanUrduGolden(unittest.TestCase):
    """Golden-file tests for the deterministic rules converter."""

    def _run_golden(self, filename):
        import json
        from core.romanize import to_roman

        path = Path(__file__).resolve().parent / "golden" / filename
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(data["sentences"]), 20 if data["style"] == "roman_urdu" else 10)
        for item in data["sentences"]:
            with self.subTest(input=item["input"]):
                self.assertEqual(to_roman(item["input"], data["style"]), item["expected"])

    def test_golden_roman_urdu(self):
        self._run_golden("roman_urdu.json")

    def test_golden_hinglish(self):
        self._run_golden("hinglish.json")

    def test_styles_differ_where_spellings_differ(self):
        from core.romanize import to_roman
        self.assertEqual(to_roman("बहुत अच्छा", "roman_urdu"), "bohat achha")
        self.assertEqual(to_roman("बहुत अच्छा", "hinglish"), "bahut acha")

    def test_loanwords_stay_english(self):
        from core.romanize import to_roman
        for style in ("roman_urdu", "hinglish"):
            self.assertEqual(to_roman("मीटिंग", style), "meeting")
            self.assertEqual(to_roman("ऑफिस", style), "office")
            self.assertEqual(to_roman("प्रोजेक्ट", style), "project")
            self.assertEqual(to_roman("लैपटॉप", style), "laptop")
            self.assertEqual(to_roman("मीटिंग में ऑफिस का प्रोजेक्ट", style), "meeting mein office ka project")

    def test_empty_and_whitespace_input(self):
        from core.romanize import to_roman
        for style in ("roman_urdu", "hinglish"):
            self.assertEqual(to_roman("", style), "")
            self.assertEqual(to_roman("   ", style), "   ")
        self.assertEqual(to_roman(None, "roman_urdu"), "")

    def test_mixed_script_numbers_and_punctuation_kept(self):
        from core.romanize import to_roman
        self.assertEqual(
            to_roman("मेरा laptop ठीक है, 5 बजे मिलते हैं!", "roman_urdu"),
            "mera laptop theek hai, 5 baje milte hain!",
        )
        # Danda and English text stay intact.
        self.assertEqual(
            to_roman("मेरा नाम अहमद है। Hello!", "roman_urdu"),
            "mera naam ahmad hai। Hello!",
        )

    def test_urdu_script_to_roman(self):
        from core.romanize import to_roman
        self.assertEqual(to_roman("میرا نام احمد ہے۔", "roman_urdu"), "mera naam ahmad hai۔")
        self.assertEqual(
            to_roman("میں آج آفس جا رہا ہوں۔", "roman_urdu"),
            "mein aaj office ja raha hoon۔",
        )
        self.assertEqual(
            to_roman("آپ کیسے ہیں؟", "roman_urdu"),
            "aap kaise hain؟",
        )

    def test_hinglish_urdu_script_differs(self):
        from core.romanize import to_roman
        self.assertEqual(to_roman("بہت اچھا", "hinglish"), "bahut acha")

    def test_unknown_style_falls_back_safely(self):
        from core.romanize import to_roman
        self.assertEqual(to_roman("मेरा नाम", "unknown"), "mera naam")


class TestConversionMethodSelection(unittest.TestCase):
    """Test Groq vs rules selection, fallback, and mocked Groq client."""

    def test_active_method_by_key_presence(self):
        from types import SimpleNamespace
        from core.convert import active_method

        self.assertEqual(active_method(SimpleNamespace(groq_api_key="")), "rules")
        self.assertEqual(active_method(SimpleNamespace(groq_api_key="   ")), "rules")
        self.assertEqual(active_method(SimpleNamespace(groq_api_key="gsk_test_fake")), "groq")
        self.assertEqual(active_method(AppConfig()), "rules")
        self.assertEqual(active_method(SimpleNamespace()), "rules")

    def test_convert_uses_rules_without_key(self):
        from core.convert import convert_text
        cfg = AppConfig(groq_api_key="")
        converted, method = convert_text("मेरा नाम अहमद है.", "roman_urdu", cfg)
        self.assertEqual(converted, "mera naam ahmad hai.")
        self.assertEqual(method, "rules")

    def test_convert_uses_groq_when_key_present(self):
        from types import SimpleNamespace
        from core.convert import convert_text

        cfg = SimpleNamespace(groq_api_key="gsk_test_fake")
        calls = []

        def fake_groq(text, style, api_key):
            calls.append((text, style, api_key))
            return "mera naam ahmad hai"

        converted, method = convert_text("मेरा नाम अहमद है", "roman_urdu", cfg, groq_call=fake_groq)
        self.assertEqual(converted, "mera naam ahmad hai")
        self.assertEqual(method, "groq")
        self.assertEqual(calls, [("मेरा नाम अहमद है", "roman_urdu", "gsk_test_fake")])

    def test_groq_failure_falls_back_to_rules(self):
        from types import SimpleNamespace
        from core.convert import convert_text

        cfg = SimpleNamespace(groq_api_key="gsk_test_fake")

        def failing_groq(text, style, api_key):
            raise TimeoutError("Groq request timed out")

        converted, method = convert_text("मैं ठीक हूँ", "roman_urdu", cfg, groq_call=failing_groq)
        self.assertEqual(converted, "main theek hoon")
        self.assertEqual(method, "rules")

    def test_groq_empty_response_falls_back_to_rules(self):
        from types import SimpleNamespace
        from core.convert import convert_text

        cfg = SimpleNamespace(groq_api_key="gsk_test_fake")
        converted, method = convert_text(
            "मैं ठीक हूँ", "hinglish", cfg, groq_call=lambda t, s, k: "   "
        )
        self.assertEqual(converted, "main thik hoon")
        self.assertEqual(method, "rules")

    def test_default_groq_call_with_mocked_client(self):
        from types import SimpleNamespace, ModuleType
        import sys
        from unittest.mock import patch
        from core.convert import convert_text, build_prompt

        recorded = {}

        class FakeCompletions:
            def create(self, **kwargs):
                recorded["kwargs"] = kwargs
                msg = SimpleNamespace(content="main theek hoon")
                return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

        class FakeClient:
            def __init__(self, api_key=None, timeout=None):
                recorded["api_key"] = api_key
                recorded["timeout"] = timeout
                self.chat = SimpleNamespace(completions=FakeCompletions())

        fake_groq = ModuleType("groq")
        fake_groq.Groq = FakeClient

        cfg = SimpleNamespace(groq_api_key="gsk_test_fake")
        with patch.dict(sys.modules, {"groq": fake_groq}):
            converted, method = convert_text("मैं ठीक हूँ", "roman_urdu", cfg)

        self.assertEqual(converted, "main theek hoon")
        self.assertEqual(method, "groq")
        self.assertEqual(recorded["api_key"], "gsk_test_fake")
        self.assertIsNotNone(recorded["timeout"])
        self.assertIn("Roman Urdu", recorded["kwargs"]["messages"][0]["content"])
        self.assertIn("English words", recorded["kwargs"]["messages"][0]["content"])
        self.assertIn("Output only the converted text", recorded["kwargs"]["messages"][0]["content"])

    def test_default_groq_call_failure_falls_back_to_rules(self):
        from types import SimpleNamespace, ModuleType
        import sys
        from unittest.mock import patch
        from core.convert import convert_text

        class FailingCompletions:
            def create(self, **kwargs):
                raise ConnectionError("network down")

        class FakeClient:
            def __init__(self, api_key=None, timeout=None):
                self.chat = SimpleNamespace(completions=FailingCompletions())

        fake_groq = ModuleType("groq")
        fake_groq.Groq = FakeClient

        cfg = SimpleNamespace(groq_api_key="gsk_test_fake")
        with patch.dict(sys.modules, {"groq": fake_groq}):
            converted, method = convert_text("बहुत अच्छा", "hinglish", cfg)
        self.assertEqual(converted, "bahut acha")
        self.assertEqual(method, "rules")

    def test_empty_and_native_and_mixed_input(self):
        from core.convert import convert_text
        cfg = AppConfig(groq_api_key="")

        self.assertEqual(convert_text("", "roman_urdu", cfg), ("", "rules"))
        self.assertEqual(convert_text("   ", "hinglish", cfg), ("   ", "rules"))
        # Native style: text untouched.
        self.assertEqual(convert_text("मेरा नाम", "native", cfg), ("मेरा नाम", "rules"))
        # Mixed script and punctuation.
        converted, method = convert_text("मेरा laptop ठीक है, 5 बजे!", "roman_urdu", cfg)
        self.assertEqual(converted, "mera laptop theek hai, 5 baje!")
        self.assertEqual(method, "rules")

    def test_prompt_for_both_styles(self):
        from core.convert import build_prompt
        self.assertIn("Roman Urdu", build_prompt("roman_urdu"))
        self.assertIn("Hinglish", build_prompt("hinglish"))

    def test_transcription_language_rule(self):
        from core.convert import transcription_language
        self.assertEqual(transcription_language("roman_urdu"), "ur")
        self.assertEqual(transcription_language("hinglish"), "hi")
        self.assertIsNone(transcription_language("native"))
        self.assertIsNone(transcription_language(None))


class _StubInstallController:
    """In-memory engine install controller for offscreen UI tests."""

    def __init__(self, state="installed"):
        self.state = state
        self.message = "Speech engine ready." if state == "installed" else "Installing speech engine..."
        self.needs_restart = False
        self.ensure_calls = []
        self.pending = []
        self.retry_calls = 0

    def current_state(self):
        return self.state, self.message, self.needs_restart

    def ensure_installed(self, then=None):
        self.ensure_calls.append(then)
        if self.state == "installed":
            if then is not None:
                then()
        elif then is not None:
            self.pending.append(then)

    def retry(self):
        self.retry_calls += 1
        self.state = "installed"
        self.message = "Speech engine ready."
        self.needs_restart = False
        pending, self.pending = self.pending, []
        for callback in pending:
            callback()


class _StubDownloadBackend:
    """In-memory download backend for offscreen model manager tests."""

    def __init__(self):
        self.available = True
        self.states = {}
        self.progress = {}
        self.errors = {}
        self.calls = []

    def get_state(self, model_id):
        return self.states.get(model_id, "not_downloaded")

    def get_progress(self, model_id):
        return self.progress.get(model_id, 0)

    def get_error(self, model_id):
        return self.errors.get(model_id, "")

    def download(self, model_id):
        self.calls.append(("download", model_id))
        self.states[model_id] = "downloading"
        self.progress[model_id] = 10

    def cancel(self, model_id):
        self.calls.append(("cancel", model_id))
        self.states[model_id] = "cancelled"

    def delete(self, model_id):
        self.calls.append(("delete", model_id))
        self.states[model_id] = "not_downloaded"


_TEST_CATALOG = [
    {"id": "small", "name": "Small", "size": "~250 MB", "notes": "Best accuracy per CPU cost"},
    {"id": "base", "name": "Base", "size": "~80 MB", "notes": "Minimum usable for English"},
    {"id": "large-v3-turbo", "name": "Large v3 Turbo", "size": "~800 MB to 1.6 GB",
     "notes": "Near-large accuracy, much faster"},
]
_TEST_RECOMMENDATION = {
    "id": "small",
    "reason": "Recommended for your 8-core CPU, 16 GB RAM",
}


class TestEngineUISections(unittest.TestCase):
    """Offscreen construction and render checks for new settings, onboarding and HUD UI."""

    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        from unittest.mock import patch
        import sys
        if QApplication.instance() is None:
            cls._qapp = QApplication(sys.argv)
        cls._install_stub = _StubInstallController()
        cls._settings_install_patch = patch(
            "ui.settings.get_install_controller", return_value=cls._install_stub
        )
        cls._onboarding_install_patch = patch(
            "ui.onboarding.get_install_controller", return_value=cls._install_stub
        )
        cls._settings_install_patch.start()
        cls._onboarding_install_patch.start()

    @classmethod
    def tearDownClass(cls):
        cls._settings_install_patch.stop()
        cls._onboarding_install_patch.stop()

    def _render(self, widget):
        from PyQt6.QtWidgets import QApplication
        widget.show()
        QApplication.processEvents()
        pixmap = widget.grab()
        self.assertFalse(pixmap.isNull())
        widget.hide()
        QApplication.processEvents()
        return pixmap

    def test_engine_ui_helpers(self):
        from ui.engine_ui import (
            format_size, parse_hotkey_combo, format_hotkey_combo, normalize_state,
            output_method_line, format_speed_result,
        )
        self.assertEqual(format_size(250), "~250 MB")
        self.assertEqual(format_size(1024), "~1 GB")
        self.assertEqual(normalize_state("in_progress"), "downloading")
        self.assertEqual(normalize_state("downloaded"), "ready")
        self.assertEqual(normalize_state("failed"), "error")
        self.assertEqual(normalize_state("canceled"), "cancelled")

        mod, key, uses_evdev = parse_hotkey_combo("alt+shift+r")
        self.assertFalse(uses_evdev)
        self.assertIn("alt", mod)
        self.assertIn("shift", mod)
        self.assertEqual(key, "r")
        self.assertEqual(format_hotkey_combo("KEY_LEFTALT+KEY_LEFTSHIFT", "KEY_R", False), "alt+shift+r")
        self.assertEqual(
            format_hotkey_combo("KEY_LEFTALT+KEY_LEFTSHIFT", "KEY_R", True),
            "KEY_LEFTALT+KEY_LEFTSHIFT+KEY_R",
        )
        evdev_mod, evdev_key, uses_evdev = parse_hotkey_combo("KEY_LEFTALT+KEY_LEFTSHIFT+KEY_R")
        self.assertTrue(uses_evdev)
        self.assertEqual(evdev_key, "KEY_R")

        self.assertEqual(format_speed_result({"seconds": 2.1, "clip_seconds": 5.0}), "2.1 s for a 5 s clip")
        slow = format_speed_result({"seconds": 7.0, "clip_seconds": 5.0})
        self.assertIn("Too slow", slow)

        class _Cfg:
            output_style = "native"
            groq_api_key = ""
        self.assertIn("Native", output_method_line(_Cfg()))

    def test_model_row_renders_every_state(self):
        from ui.settings import ModelRow
        model = _TEST_CATALOG[0]

        row = ModelRow(model)
        self.assertEqual(row.lbl_status.text(), "Not downloaded")
        self.assertEqual(row.btn_action.text(), "Download")
        self.assertTrue(row.progress_row.isHidden())
        self._render(row)

        row.set_state("downloading", progress=42)
        self.assertEqual(row.lbl_status.text(), "Downloading")
        self.assertEqual(row.btn_action.text(), "Cancel")
        self.assertFalse(row.progress_row.isHidden())
        self.assertEqual(row.lbl_percent.text(), "42%")
        self._render(row)

        row.set_selected(False)
        row.set_state("ready")
        self.assertEqual(row.lbl_status.text(), "Ready")
        self.assertEqual(row.btn_action.text(), "Select")
        self._render(row)

        row.set_selected(True)
        self.assertEqual(row.lbl_status.text(), "Selected")
        self.assertEqual(row.btn_action.text(), "Delete")
        self._render(row)

        row.set_state("error", error="No network connection")
        self.assertEqual(row.lbl_status.text(), "Download failed")
        self.assertFalse(row.lbl_error.isHidden())
        self.assertIn("No network", row.lbl_error.fullText())
        self._render(row)

        row.set_state("cancelled")
        self.assertEqual(row.lbl_status.text(), "Cancelled")
        self.assertEqual(row.btn_action.text(), "Download")
        self._render(row)

        row.set_recommended(True)
        self.assertFalse(row.lbl_badge.isHidden())
        self._render(row)

    def test_model_manager_renders_states_and_actions(self):
        from core.config import AppConfig
        from ui.settings import ModelManagerWidget

        cfg = AppConfig()
        backend = _StubDownloadBackend()
        backend.states = {"small": "downloading", "base": "error", "large-v3-turbo": "ready"}
        backend.progress = {"small": 42}
        backend.errors = {"base": "Disk full"}

        manager = ModelManagerWidget(
            cfg, catalog=_TEST_CATALOG, backend=backend, recommended_id="small"
        )
        self.assertEqual(manager.rows["small"].lbl_status.text(), "Downloading")
        self.assertEqual(manager.rows["small"].lbl_percent.text(), "42%")
        self.assertEqual(manager.rows["base"].lbl_status.text(), "Download failed")
        self.assertEqual(manager.rows["large-v3-turbo"].lbl_status.text(), "Ready")
        self.assertEqual(manager.rows["large-v3-turbo"].btn_action.text(), "Select")
        self.assertTrue(manager.rows["small"].recommended)
        self.assertIn("Models folder:", manager.lbl_folder.fullText())
        self._render(manager)

        # Cancel the downloading model
        manager.rows["small"].btn_action.click()
        self.assertIn(("cancel", "small"), backend.calls)
        self.assertEqual(manager.rows["small"].state, "cancelled")

        # Select a ready model
        manager.rows["large-v3-turbo"].btn_action.click()
        self.assertEqual(cfg.local_model, "large-v3-turbo")
        self.assertEqual(manager.rows["large-v3-turbo"].lbl_status.text(), "Selected")
        self.assertEqual(manager.rows["large-v3-turbo"].btn_action.text(), "Delete")

        # Download a model that is not downloaded
        backend.states["base"] = "not_downloaded"
        backend.errors = {}
        manager.refresh()
        manager.rows["base"].btn_action.click()
        self.assertIn(("download", "base"), backend.calls)
        self.assertEqual(manager.rows["base"].state, "downloading")

        # Delete the selected model
        backend.states["large-v3-turbo"] = "ready"
        manager.refresh()
        manager.rows["large-v3-turbo"].btn_action.click()
        self.assertIn(("delete", "large-v3-turbo"), backend.calls)
        self.assertEqual(manager.rows["large-v3-turbo"].state, "not_downloaded")
        self.assertEqual(cfg.local_model, "")
        manager._timer.stop()

        # Refresh automatically picks up progress updates
        backend.states["base"] = "downloading"
        backend.progress["base"] = 77
        manager.refresh()
        self.assertEqual(manager.rows["base"].lbl_percent.text(), "77%")
        backend.states["base"] = "ready"
        backend.progress["base"] = 100
        manager.refresh()
        self.assertEqual(manager.rows["base"].lbl_status.text(), "Ready")
        manager._timer.stop()

    def test_settings_sections_render_and_apply(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QApplication
        from core.config import AppConfig
        from ui.settings import EngineSection, ModelsSection, OutputSection, RecordingSection

        cfg = AppConfig(groq_api_key="")
        engine = EngineSection(
            cfg, recommendation=_TEST_RECOMMENDATION, catalog=_TEST_CATALOG
        )
        self.assertIn("8-core CPU", engine.lbl_reason.text())
        self._render(engine)
        engine.radio_local.setChecked(True)
        engine.chk_fallback.setChecked(False)
        engine.chk_vad.setChecked(False)
        engine.apply_to_config(cfg)
        self.assertEqual(cfg.engine, "local")
        self.assertFalse(cfg.fallback_enabled)
        self.assertFalse(cfg.vad_filter)

        backend = _StubDownloadBackend()
        models = ModelsSection(cfg, catalog=_TEST_CATALOG, backend=backend, recommended_id="small")
        self._render(models)
        models.apply_to_config(cfg)
        self.assertEqual(cfg.local_model, "small")

        output = OutputSection(cfg)
        self._render(output)
        idx = output.combo_style.findData("roman_urdu")
        output.combo_style.setCurrentIndex(idx)
        self.assertEqual(output.lbl_method.text(), "Using offline rules")
        output.set_has_api_key(True)
        self.assertEqual(output.lbl_method.text(), "Using Groq for conversion")
        output.input_vocabulary.setText("React, Supabase")
        output.apply_to_config(cfg)
        self.assertEqual(cfg.output_style, "roman_urdu")
        self.assertEqual(cfg.custom_vocabulary, "React, Supabase")

        recording = RecordingSection(cfg)
        self._render(recording)
        recording.chk_cleanup.setChecked(True)
        recording.apply_to_config(cfg)
        self.assertTrue(cfg.cleanup_enabled)
        self.assertEqual(cfg.recording_retention_hours, 24)
        self.assertIn("r", cfg.retranscribe_hotkey.lower())

        # Speed test result line via a stubbed core.models speed test
        cfg.local_model = "small"
        with patch("ui.settings.run_speed_test", return_value={"seconds": 2.1, "clip_seconds": 5.0}):
            recording.btn_test_speed.click()
            if recording._speed_worker is not None:
                recording._speed_worker.wait(2000)
            QApplication.processEvents()
        self.assertEqual(recording.lbl_speed_result.text(), "2.1 s for a 5 s clip")
        self.assertEqual(recording.btn_test_speed.text(), "Test Speed")

        with patch("ui.settings.run_speed_test", return_value={"seconds": 9.0, "clip_seconds": 5.0}):
            recording.btn_test_speed.click()
            if recording._speed_worker is not None:
                recording._speed_worker.wait(2000)
            QApplication.processEvents()
        self.assertIn("Too slow", recording.lbl_speed_result.text())

    def test_settings_dialog_constructs_and_applies_new_fields(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QApplication
        from core.config import AppConfig
        from ui.settings import SettingsDialog

        cfg = AppConfig(groq_api_key="gsk_test_key")
        backend = _StubDownloadBackend()
        dlg = SettingsDialog(
            cfg,
            model_backend=backend,
            catalog=_TEST_CATALOG,
            hardware={"cores": 8, "ram_gb": 16.0, "cuda": False, "vram_gb": 0.0, "gpu_failed": False},
            recommendation=_TEST_RECOMMENDATION,
        )
        tab_names = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
        for expected in ("Offline && Models", "Output && Recording"):
            self.assertIn(expected, tab_names)
        for i in range(dlg.tabs.count()):
            dlg.tabs.setCurrentIndex(i)
            self._render(dlg)

        dlg.output_section.combo_style.setCurrentIndex(
            dlg.output_section.combo_style.findData("hinglish")
        )
        dlg.output_section.input_vocabulary.setText("Supabase, Blender")
        dlg.engine_section.radio_local.setChecked(True)
        dlg.recording_section.spin_retention.setValue(12)
        dlg.recording_section.chk_cleanup.setChecked(True)

        with patch("ui.settings.set_autostart", lambda *a, **k: None), \
             patch.object(AppConfig, "save", lambda self: None):
            dlg._save_settings()

        self.assertEqual(cfg.output_style, "hinglish")
        self.assertEqual(cfg.custom_vocabulary, "Supabase, Blender")
        self.assertEqual(cfg.engine, "local")
        self.assertEqual(cfg.recording_retention_hours, 12)
        self.assertTrue(cfg.cleanup_enabled)
        self.assertIsInstance(cfg.retranscribe_hotkey, str)
        self.assertIn("r", cfg.retranscribe_hotkey.lower())

    def test_onboarding_engine_choice_and_offline_model_step(self):
        from PyQt6.QtWidgets import QApplication
        from core.config import AppConfig
        from ui.onboarding import OnboardingWizard

        cfg = AppConfig(groq_api_key="")
        wiz = OnboardingWizard(cfg, catalog=_TEST_CATALOG, recommendation=_TEST_RECOMMENDATION)
        self.assertEqual(wiz.current_step, 0)
        self._render(wiz)

        # Step 0 -> Step 1 engine choice
        wiz._on_next()
        self.assertEqual(wiz.current_step, 1)
        self.assertTrue(wiz.radio_engine_groq.isChecked())
        self._render(wiz)

        # Offline choice goes to the offline model step
        wiz.radio_engine_offline.setChecked(True)
        self.assertEqual(wiz._engine, "local")
        wiz._on_next()
        self.assertEqual(wiz.current_step, 3)
        self.assertEqual(wiz.lbl_offline_model.text(), "Small")
        self.assertEqual(wiz.lbl_offline_size.text(), "~250 MB")
        self.assertFalse(wiz.lbl_offline_badge.isHidden())
        self._render(wiz)

        # Pick another model
        base_idx = wiz.combo_offline_model.findData("base")
        wiz.combo_offline_model.setCurrentIndex(base_idx)
        self.assertEqual(wiz.lbl_offline_model.text(), "Base")
        self.assertTrue(wiz.lbl_offline_badge.isHidden())
        self._render(wiz)

        wiz._on_next()
        self.assertEqual(wiz.current_step, 4)
        self.assertEqual(cfg.engine, "local")
        self.assertEqual(cfg.local_model, "base")
        wiz._on_next()
        self.assertEqual(wiz.current_step, 5)
        self.assertIn("Offline", wiz.lbl_summary_engine.text())
        self._render(wiz)
        wiz.close()
        QApplication.processEvents()

        # Groq path is unchanged: choice -> Groq API key step
        cfg_groq = AppConfig(groq_api_key="gsk_test_key")
        wiz_groq = OnboardingWizard(cfg_groq, catalog=_TEST_CATALOG, recommendation=_TEST_RECOMMENDATION)
        wiz_groq._on_next()
        self.assertEqual(wiz_groq.current_step, 1)
        self.assertTrue(wiz_groq.radio_engine_groq.isChecked())
        wiz_groq._on_next()
        self.assertEqual(wiz_groq.current_step, 2)
        self.assertIsNotNone(wiz_groq.input_api_key)
        self.assertEqual(cfg_groq.engine, "groq")
        self._render(wiz_groq)
        wiz_groq.close()
        QApplication.processEvents()

    def test_hud_saved_hint_and_fallback_states_render(self):
        from PyQt6.QtCore import Qt, QPointF
        from PyQt6.QtGui import QMouseEvent
        from ui.hud import RecordingHUD

        hud = RecordingHUD()
        hud.set_saved(error_details="Network unreachable")
        self.assertEqual(hud.state, "saved")
        self.assertTrue(hud.recovery_available)
        self.assertTrue(hud.status_message)
        self.assertEqual((hud.width(), hud.height()), (420, 58))
        self.assertEqual(hud.windowTitle(), "FreeFlow HUD")
        self._render(hud)

        retries = []
        hud.retry_requested.connect(lambda: retries.append(True))
        c = hud._retry_rect.center()
        hud.mousePressEvent(QMouseEvent(
            QMouseEvent.Type.MouseButtonPress, c, c,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier
        ))
        self.assertEqual(retries, [True])

        hud.set_hint()
        self.assertEqual(hud.state, "hint")
        self.assertTrue(hud.status_message)
        self._render(hud)

        hud.set_fallback_hint()
        self.assertEqual(hud.state, "fallback")
        self.assertTrue(hud.status_message)
        self._render(hud)
        hud.hide_hud()

    def test_engine_install_status_bar_and_download_wait(self):
        from core.config import AppConfig
        from ui.settings import EngineSection, ModelsSection

        cfg = AppConfig(groq_api_key="")
        controller = _StubInstallController(state="error")
        controller.message = "Could not install the speech engine. Check your internet connection and try again."
        engine = EngineSection(
            cfg, recommendation=_TEST_RECOMMENDATION, catalog=_TEST_CATALOG,
            install_controller=controller,
        )
        self.assertIn("internet", engine.install_status.lbl_status.text())
        self.assertFalse(engine.install_status.btn_retry.isHidden())
        engine.install_status.btn_retry.click()
        self.assertEqual(controller.retry_calls, 1)

        # Download waits for the engine install and then starts automatically
        backend = _StubDownloadBackend()
        waiting = _StubInstallController(state="installing")
        models = ModelsSection(
            cfg, catalog=_TEST_CATALOG, backend=backend, recommended_id="small",
            install_controller=waiting,
        )
        models.manager.rows["base"].btn_action.click()
        self.assertEqual(backend.calls, [])
        self.assertIn("Installing speech engine", models.manager.lbl_notice.text())
        self._render(models)
        waiting.state = "installed"
        pending, waiting.pending = waiting.pending, []
        for callback in pending:
            callback()
        self.assertIn(("download", "base"), backend.calls)
        self.assertEqual(models.manager.rows["base"].state, "downloading")
        models.manager._timer.stop()

    def test_main_window_settings_includes_new_sections(self):
        from unittest.mock import patch
        from PyQt6.QtWidgets import QApplication
        from core.config import AppConfig
        from core.history import HistoryManager
        from ui.main_window import MainWindow

        cfg = AppConfig()
        hist = HistoryManager()
        with patch("ui.settings.get_recommendation", return_value=_TEST_RECOMMENDATION), \
             patch("ui.settings.load_catalog", return_value=_TEST_CATALOG), \
             patch("ui.settings.CoreDownloadBackend") as backend_cls:
            backend_cls.return_value = _StubDownloadBackend()
            win = MainWindow(cfg, hist)
        self.assertTrue(hasattr(win, "engine_section"))
        self.assertTrue(hasattr(win, "models_section"))
        self.assertTrue(hasattr(win, "output_section"))
        self.assertTrue(hasattr(win, "recording_section"))
        win._switch_tab(2)
        pixmap = self._render(win)
        self.assertFalse(pixmap.isNull())
        win.close()
        QApplication.processEvents()


class TestPlatformPaths(unittest.TestCase):
    """Platform-mocked tests for Windows and macOS paths and helpers."""

    def test_windows_paths(self):
        import tempfile
        from unittest.mock import patch
        import core.platform as plat
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(plat, "is_windows", return_value=True), \
                 patch.object(plat, "is_macos", return_value=False), \
                 patch.object(plat, "is_linux", return_value=False), \
                 patch.dict(os.environ, {"APPDATA": tmp + "/roaming", "LOCALAPPDATA": tmp + "/local"}):
                self.assertEqual(plat.get_config_dir(), Path(tmp) / "roaming" / "FreeFlow")
                self.assertEqual(plat.get_cache_dir(), Path(tmp) / "local" / "FreeFlow" / "cache")
                self.assertEqual(plat.get_data_dir(), Path(tmp) / "local" / "FreeFlow")
                self.assertEqual(plat.get_display_name(), "Windows")

    def test_macos_paths(self):
        import tempfile
        from unittest.mock import patch
        import core.platform as plat
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(plat, "is_windows", return_value=False), \
                 patch.object(plat, "is_macos", return_value=True), \
                 patch.object(plat, "is_linux", return_value=False), \
                 patch.dict(os.environ, {"HOME": tmp}):
                self.assertEqual(plat.get_config_dir(), Path(tmp) / "Library" / "Application Support" / "FreeFlow")
                self.assertEqual(plat.get_cache_dir(), Path(tmp) / "Library" / "Caches" / "FreeFlow")
                self.assertEqual(plat.get_data_dir(), Path(tmp) / "Library" / "Application Support" / "FreeFlow")
                self.assertEqual(plat.get_display_name(), "macOS")

    def test_macos_ffmpeg_discovery(self):
        import tempfile
        from unittest.mock import patch
        import core.platform as plat
        with tempfile.TemporaryDirectory() as tmp:
            bundled = Path(tmp) / "Library" / "Application Support" / "FreeFlow" / "ffmpeg" / "ffmpeg"
            bundled.parent.mkdir(parents=True)
            bundled.write_text("#!/bin/sh\n", encoding="utf-8")
            os.chmod(bundled, 0o755)
            with patch.object(plat, "is_windows", return_value=False), \
                 patch.object(plat, "is_macos", return_value=True), \
                 patch.object(plat, "is_linux", return_value=False), \
                 patch.object(plat.shutil, "which", return_value=None), \
                 patch.dict(os.environ, {"HOME": tmp}):
                self.assertEqual(plat.find_ffmpeg(), str(bundled))

    def test_linux_cache_and_recording_store(self):
        import tempfile
        from unittest.mock import patch
        import core.platform as plat
        import core.recording_store as store
        import core.models as models
        import core.chunker as chunker
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "legacy"
            legacy.mkdir()
            with patch.object(store, "get_cache_dir", return_value=legacy):
                self.assertEqual(store.cache_dir(), legacy)
                self.assertEqual(store.last_recording_path(), legacy / "last_recording.wav")
            with patch.object(models, "get_cache_dir", return_value=legacy):
                self.assertEqual(models.models_dir(create=False), legacy / "models")
            with patch.object(chunker, "find_ffmpeg", return_value=None):
                self.assertFalse(chunker.ffmpeg_available())
                self.assertIsNone(chunker.encode_to_flac(os.path.join(tmp, "missing.wav")))
            with patch.object(chunker, "find_ffmpeg", return_value="/usr/bin/ffmpeg"):
                self.assertTrue(chunker.ffmpeg_available())


class TestCrossPlatformEngine(unittest.TestCase):
    """Platform-mocked tests for runtime selection and CUDA notes."""

    def test_runtime_python_urls_per_platform(self):
        from unittest.mock import patch
        import core.engine_installer as inst
        cases = [
            (True, False, "x86_64", "windows-msvc"),
            (False, True, "arm64", "aarch64-apple-darwin"),
            (False, True, "x86_64", "x86_64-apple-darwin"),
            (False, False, "x86_64", "x86_64-unknown-linux-gnu"),
        ]
        for is_win, is_mac, machine, expected in cases:
            with patch.object(inst, "is_windows", return_value=is_win), \
                 patch.object(inst, "is_macos", return_value=is_mac), \
                 patch.object(inst._platform, "machine", return_value=machine):
                url = inst.runtime_python_url()
                self.assertIsNotNone(url)
                self.assertIn(expected, url)

    def test_windows_runtime_python_path_and_extract(self):
        import io
        import tarfile
        import tempfile
        from unittest.mock import patch
        import core.engine_installer as inst
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)

            def fake_download(url, dest):
                dest = Path(dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with tarfile.open(dest, "w:gz") as tar:
                    payload = b"fake-python"
                    info = tarfile.TarInfo("python/python.exe")
                    info.size = len(payload)
                    tar.addfile(info, io.BytesIO(payload))

            with patch.object(inst, "is_windows", return_value=True), \
                 patch.object(inst, "is_macos", return_value=False), \
                 patch.object(inst._platform, "machine", return_value="AMD64"):
                installer = inst.EngineInstaller(data_dir=data_dir, download=fake_download)
                python = installer._ensure_runtime_python(lambda _m: None)
                self.assertEqual(python.name, "python.exe")
                self.assertTrue(python.is_file())

    def test_venv_site_packages_windows_layout(self):
        import tempfile
        from core.engine_installer import EngineInstaller
        with tempfile.TemporaryDirectory() as tmp:
            venv = Path(tmp)
            site = venv / "Lib" / "site-packages"
            site.mkdir(parents=True)
            self.assertEqual(EngineInstaller._venv_site_packages(venv), site)

    def test_gpu_library_specs_and_notes(self):
        from unittest.mock import patch
        import core.cuda_support as cuda
        gpu = cuda.NvidiaGpu(name="Quadro M5000M", compute_capability="5.2")
        modern = cuda.NvidiaGpu(name="RTX 4070", compute_capability="8.9")
        with patch.object(cuda.sys, "platform", "darwin"):
            self.assertEqual(cuda.gpu_library_specs(modern), [])
            self.assertIn("CPU", cuda.platform_gpu_note(modern))
            self.assertIn("no NVIDIA CUDA", cuda.platform_gpu_note(modern))
        with patch.object(cuda.sys, "platform", "win32"):
            specs = cuda.gpu_library_specs(modern)
            self.assertIn("nvidia-cublas-cu12", specs)
            self.assertIn("nvidia-cudnn-cu12", specs)
            with patch.object(cuda, "maxwell_runtime_supported_platform", return_value=False):
                self.assertEqual(cuda.gpu_library_specs(gpu), [])
                self.assertIn("Linux", cuda.platform_gpu_note(gpu))
        with patch.object(cuda.sys, "platform", "linux"):
            self.assertIn("nvidia-cublas-cu12", cuda.gpu_library_specs(modern))

    def test_engine_installer_uses_platform_data_dir(self):
        import tempfile
        from unittest.mock import patch
        import core.engine_installer as inst
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(inst, "get_data_dir", return_value=Path(tmp)):
                self.assertEqual(inst.app_data_dir(), Path(tmp))
                self.assertEqual(inst.fallback_packages_dir(), Path(tmp) / "engine_packages")


class TestCrossPlatformHotkeyAndAutostart(unittest.TestCase):
    def test_display_hotkey_labels(self):
        from unittest.mock import patch
        import core.platform as plat
        cfg = AppConfig(hotkey_modifier="KEY_LEFTMETA", hotkey_key="KEY_R")
        with patch.object(plat, "is_macos", return_value=True), patch.object(plat, "is_windows", return_value=False):
            self.assertIn("Cmd", cfg.get_display_hotkey())
        with patch.object(plat, "is_macos", return_value=False), patch.object(plat, "is_windows", return_value=True):
            self.assertIn("Win", cfg.get_display_hotkey())
        with patch.object(plat, "is_macos", return_value=False), patch.object(plat, "is_windows", return_value=False):
            self.assertIn("Super", cfg.get_display_hotkey())

    def test_frozen_macos_exec_command_uses_app_bundle(self):
        import sys
        from unittest.mock import patch
        import core.autostart as autostart
        fake_exe = "/Applications/FreeFlow.app/Contents/MacOS/freeflow"
        with patch.object(sys, "frozen", True, create=True), \
             patch.object(sys, "executable", fake_exe), \
             patch.object(autostart, "is_macos", return_value=True), \
             patch.object(autostart, "is_windows", return_value=False), \
             patch.object(autostart, "is_linux", return_value=False):
            cmd = autostart._get_exec_command(True)
            self.assertIn("/usr/bin/open", cmd)
            self.assertIn("FreeFlow.app", cmd)
            self.assertIn("--minimized", cmd)

    def test_macos_autostart_writes_plist_and_calls_launchctl(self):
        import tempfile
        from unittest.mock import patch, MagicMock
        from pathlib import Path as _Path
        import core.autostart as autostart
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(_Path, "home", return_value=_Path(tmp)), \
                 patch.object(autostart, "_get_exec_command", return_value="/usr/bin/open -a /Applications/FreeFlow.app --args --autostart"), \
                 patch.object(autostart.subprocess, "run", return_value=MagicMock(returncode=0)) as run_mock:
                self.assertTrue(autostart._set_autostart_macos(True, False))
                plist = _Path(tmp) / "Library" / "LaunchAgents" / "com.freeflow.app.plist"
                self.assertTrue(plist.is_file())
                calls = [c.args[0] for c in run_mock.call_args_list]
                self.assertTrue(any("bootstrap" in " ".join(c) for c in calls))
                self.assertTrue(autostart._set_autostart_macos(False, False))
                self.assertFalse(plist.exists())

    def test_windows_autostart_registry_run_key(self):
        import sys
        import types
        from unittest.mock import patch
        import core.autostart as autostart
        values = {}
        class FakeKey:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        fake_winreg = types.SimpleNamespace(
            HKEY_CURRENT_USER=0,
            KEY_SET_VALUE=1,
            REG_SZ=1,
            OpenKey=lambda *a, **k: FakeKey(),
            SetValueEx=lambda key, name, reserved, kind, value: values.__setitem__(name, value),
            DeleteValue=lambda key, name: None,
        )
        with patch.dict(sys.modules, {"winreg": fake_winreg}), \
             patch.object(autostart, "_get_exec_command", return_value='"C:\\FreeFlow\\freeflow.exe" --autostart'):
            self.assertTrue(autostart._set_autostart_windows(True, False))
            self.assertIn("FreeFlow", values)
            self.assertIn("freeflow.exe", values["FreeFlow"])


class TestCrossPlatformRecorderAndInjector(unittest.TestCase):
    def test_recorder_windows_ffmpeg_fallback(self):
        import tempfile
        from unittest.mock import patch
        from core.recorder import AudioRecorder
        captured = {}
        class FakeProc:
            def __init__(self, cmd, **kwargs):
                captured["cmd"] = cmd
                captured["kwargs"] = kwargs
            def poll(self):
                return None
            def send_signal(self, sig):
                pass
            def terminate(self):
                pass
            def kill(self):
                pass
            def wait(self, timeout=None):
                return 0
        with tempfile.TemporaryDirectory() as tmp:
            rec = AudioRecorder(output_path=os.path.join(tmp, "a.wav"))
            with patch("core.recorder.is_windows", return_value=True), \
                 patch("core.recorder.is_macos", return_value=False), \
                 patch("core.recorder.is_linux", return_value=False), \
                 patch("core.recorder.find_ffmpeg", return_value="C:/ffmpeg/bin/ffmpeg.exe"), \
                 patch("core.recorder.subprocess.Popen", side_effect=FakeProc):
                self.assertTrue(rec._start_native_fallback())
                self.assertIn("dshow", captured["cmd"])
                self.assertIn("audio=default", captured["cmd"])
                self.assertIn("creationflags", captured["kwargs"])
                rec._is_recording = False

    def test_recorder_macos_ffmpeg_fallback(self):
        import tempfile
        from unittest.mock import patch
        from core.recorder import AudioRecorder
        captured = {}
        class FakeProc:
            def __init__(self, cmd, **kwargs):
                captured["cmd"] = cmd
        with tempfile.TemporaryDirectory() as tmp:
            rec = AudioRecorder(output_path=os.path.join(tmp, "a.wav"))
            with patch("core.recorder.is_windows", return_value=False), \
                 patch("core.recorder.is_macos", return_value=True), \
                 patch("core.recorder.is_linux", return_value=False), \
                 patch("core.recorder.find_ffmpeg", return_value="/opt/homebrew/bin/ffmpeg"), \
                 patch("core.recorder.subprocess.Popen", side_effect=FakeProc):
                self.assertTrue(rec._start_native_fallback())
                self.assertIn("avfoundation", captured["cmd"])
                self.assertIn(":default", captured["cmd"])
                rec._is_recording = False

    def test_recorder_macos_missing_backend_message(self):
        import tempfile
        from unittest.mock import patch
        from core.recorder import AudioRecorder
        with tempfile.TemporaryDirectory() as tmp:
            rec = AudioRecorder(output_path=os.path.join(tmp, "a.wav"))
            from unittest.mock import MagicMock
            rec.error_occurred = MagicMock()
            with patch("core.recorder.is_windows", return_value=False), \
                 patch("core.recorder.is_macos", return_value=True), \
                 patch("core.recorder.is_linux", return_value=False), \
                 patch("core.recorder.find_ffmpeg", return_value=None):
                self.assertFalse(rec._start_native_fallback())
                message = rec.error_occurred.emit.call_args[0][0]
                self.assertIn("Microphone", message)

    def test_injector_macos_pbcopy_fallback(self):
        import sys
        import types
        from unittest.mock import patch
        import core.injector as injector
        calls = []
        class FakePopen:
            def __init__(self, args, **kwargs):
                calls.append(args)
                self.returncode = 0
            def communicate(self, input=None, timeout=None):
                return (b"", b"")
        class BadPyperclip:
            @staticmethod
            def copy(text):
                raise RuntimeError("no clipboard")
        with patch.object(injector, "is_linux", return_value=False), \
             patch.object(injector, "is_macos", return_value=True), \
             patch.object(injector, "is_windows", return_value=False), \
             patch.dict(sys.modules, {"pyperclip": BadPyperclip}), \
             patch.object(injector.shutil, "which", side_effect=lambda name: "/usr/bin/pbcopy" if name == "pbcopy" else None), \
             patch.object(injector.subprocess, "Popen", FakePopen):
            self.assertTrue(injector.TextInjector().copy_to_clipboard("hello"))
            self.assertIn(["pbcopy"], calls)


class TestSavedRecordingRetryFlow(unittest.TestCase):
    """Last recording is kept after success; Alt+Shift+R replays it repeatedly."""

    def setUp(self):
        import tempfile
        from core import recording_store
        self.tmp = tempfile.TemporaryDirectory()
        self._old_xdg = os.environ.get("XDG_CACHE_HOME")
        os.environ["XDG_CACHE_HOME"] = self.tmp.name
        recording_store.reset_session_state()

    def tearDown(self):
        from core import recording_store
        recording_store.reset_session_state()
        if self._old_xdg is None:
            os.environ.pop("XDG_CACHE_HOME", None)
        else:
            os.environ["XDG_CACHE_HOME"] = self._old_xdg
        self.tmp.cleanup()

    def _make_controller(self, show_hud=True):
        from app import FreeFlowApplication
        from core.transcriber import Transcriber

        class _Hud:
            def __init__(self):
                self.states = []
                self.errors = []
                self.fallback = False

            def set_state(self, state, message=None):
                self.states.append((state, message))

            def set_error(self, message="", error_details="", recovery_available=False):
                self.errors.append((message, error_details, recovery_available))

            def set_fallback_hint(self):
                self.fallback = True

        class _Tray:
            def __init__(self):
                self.states = []
                self.warnings = []
                self.infos = []
                self.errors = []

            def set_state(self, state):
                self.states.append(state)

            def notify_warning(self, msg):
                self.warnings.append(msg)

            def notify_error(self, msg):
                self.errors.append(msg)

            def notify_info(self, msg):
                self.infos.append(msg)

            def set_recovery_audio_available(self, available, duration=0.0):
                pass

        class _Window:
            def __init__(self):
                self.states = []

            def set_app_state(self, state):
                self.states.append(state)

            def set_recovery_audio_available(self, available, duration=0.0):
                pass

        class _Injector:
            def __init__(self):
                self.texts = []

            def inject_or_clipboard(self, text):
                self.texts.append(text)
                return True, "injected"

        class _History:
            def __init__(self):
                self.entries = []

            def add_entry(self, text, duration):
                self.entries.append((text, duration))

        class _Recorder:
            is_recording = False

        cfg = AppConfig(
            engine="groq", groq_api_key="gsk_test", show_hud=show_hud,
            format_text=False, cleanup_enabled=False, output_style="native",
        )
        controller = FreeFlowApplication.__new__(FreeFlowApplication)
        controller.config = cfg
        controller.history = _History()
        controller.injector = _Injector()
        controller.hud = _Hud()
        controller.tray = _Tray()
        controller.main_window = _Window()
        controller.recorder = _Recorder()
        controller._transcriber = None
        controller._current_groq_worker = None
        controller._current_retranscribe_worker = None
        controller._recovery_audio_path = None
        controller._recovery_audio_duration = 0.0
        controller._recovery_audio_available = False
        controller._last_error = None
        controller._fallback_active = False
        return controller

    def test_successful_transcription_keeps_saved_recording(self):
        from core import recording_store
        path = recording_store.last_recording_path()
        _write_synthetic_wav(path, [(0.4, "tone")])
        size_before = path.stat().st_size
        controller = self._make_controller()
        controller._on_transcription_completed("hello world", 0.4)
        self.assertTrue(path.is_file(), "successful dictation must keep the saved recording")
        self.assertTrue(recording_store.has_recording())
        self.assertEqual(path.stat().st_size, size_before)
        self.assertEqual(controller.history.entries, [("hello world", 0.4)])
        self.assertEqual(controller.injector.texts, ["hello world"])
        self.assertEqual(controller.hud.states[-1][0], "done")

    def test_retry_works_after_success_and_keeps_recording(self):
        from unittest.mock import patch
        from core import recording_store
        path = recording_store.last_recording_path()
        _write_synthetic_wav(path, [(0.4, "tone")])
        controller = self._make_controller()
        controller._on_transcription_completed("first pass", 0.4)
        self.assertTrue(recording_store.has_recording())

        created = []

        class _Sig:
            def __init__(self):
                self.cbs = []

            def connect(self, cb):
                self.cbs.append(cb)

        class _FakeWorker:
            def __init__(self, config, audio_path, transcriber=None):
                self.config = config
                self.audio_path = audio_path
                self.completed = _Sig()
                self.error = _Sig()
                self.started = False
                created.append(self)

            def start(self):
                self.started = True

            def isRunning(self):
                return False

        with patch("app.RetranscribeWorker", _FakeWorker):
            controller.on_retranscribe()
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].audio_path, str(path))
        self.assertTrue(created[0].started)
        self.assertEqual(controller.hud.states[-1], ("transcribing", "Retrying transcription..."))
        self.assertEqual(controller.tray.states[-1], "transcribing")

        # Simulate the retranscribe worker completing.
        controller._on_retranscribe_completed("second pass", 0.4)
        self.assertTrue(path.is_file(), "retranscribe must not delete the saved recording")
        self.assertTrue(recording_store.has_recording())
        self.assertEqual(controller.injector.texts, ["first pass", "second pass"])

    def test_retry_without_recording_shows_clear_message(self):
        from core import recording_store
        controller = self._make_controller()
        self.assertFalse(recording_store.has_recording())
        controller.on_retranscribe()
        self.assertEqual(controller.hud.states[-1], ("done", "No saved recording"))
        self.assertIn("No saved recording", controller.tray.warnings)
        self.assertEqual(controller.injector.texts, [])

    def test_repeated_retries_keep_saved_recording(self):
        from unittest.mock import patch
        from core import recording_store
        path = recording_store.last_recording_path()
        _write_synthetic_wav(path, [(0.4, "tone")])
        controller = self._make_controller()

        class _Sig:
            def __init__(self):
                self.cbs = []

            def connect(self, cb):
                self.cbs.append(cb)

        created = []

        class _FakeWorker:
            def __init__(self, config, audio_path, transcriber=None):
                self.audio_path = audio_path
                self.completed = _Sig()
                self.error = _Sig()
                created.append(self)

            def start(self):
                pass

            def isRunning(self):
                return False

        with patch("app.RetranscribeWorker", _FakeWorker):
            for i in range(3):
                controller.on_retranscribe()
                controller._on_retranscribe_completed(f"try {i}", 0.4)
                self.assertTrue(path.is_file())
                self.assertTrue(recording_store.has_recording())
        self.assertEqual(len(created), 3)
        self.assertEqual(controller.injector.texts, ["try 0", "try 1", "try 2"])


if __name__ == "__main__":
    unittest.main()
