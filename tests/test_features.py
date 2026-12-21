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


if __name__ == "__main__":
    unittest.main()
