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
        import sys
        if QApplication.instance() is None:
            cls._qapp = QApplication(sys.argv)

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


if __name__ == "__main__":
    unittest.main()
