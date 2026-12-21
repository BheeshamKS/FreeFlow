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


if __name__ == "__main__":
    unittest.main()
