"""
FreeFlow Settings Dialog
Provides a tabbed preferences window for API keys, global hotkey binding,
model selection, audio parameters, and system startup behavior.
"""

import logging
import os
import subprocess
from pathlib import Path

try:
    from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QThread
    from PyQt6.QtWidgets import (
        QDialog, QTabWidget, QWidget, QVBoxLayout, QHBoxLayout,
        QFormLayout, QLabel, QLineEdit, QPushButton, QComboBox,
        QRadioButton, QButtonGroup, QCheckBox, QTextEdit,
        QDoubleSpinBox, QMessageBox, QGroupBox, QScrollArea,
        QProgressBar, QSpinBox, QFrame, QSizePolicy
    )
except ImportError:
    class QDialog:
        pass
    def pyqtSignal(*args):
        return None

from core.config import AppConfig
from core.groq_client import GroqService
from core.recorder import list_input_devices
from core.autostart import set_autostart
from core.updater import UpdateManager
from core.version import APP_VERSION
from core.theme import (
    get_application_stylesheet, DARK_CARD, DARK_CARD_BORDER, DARK_CARD_BORDER_HOVER,
    PRIMARY_BLUE, ACCENT_GREEN, ACCENT_RED, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_TERTIARY,
    SPACE_XS, SPACE_SM, SPACE_MD, SPACE_LG, SPACE_XL,
    RADIUS_MD, PROGRESS_HEIGHT
)
from ui.shortcut_recorder import ShortcutRecorderWidget
from core.engine_installer import (
    STATE_ERROR as ENGINE_STATE_ERROR,
    STATE_INSTALLED as ENGINE_STATE_INSTALLED,
    STATE_INSTALLING as ENGINE_STATE_INSTALLING,
)
from ui.engine_install import get_install_controller, restart_application
from ui.engine_ui import (
    NOT_DOWNLOADED, DOWNLOADING, READY, ERROR, CANCELLED, VALID_STATES,
    normalize_state, normalize_model, load_catalog, models_dir, get_recommendation,
    CoreDownloadBackend, output_method_line, run_speed_test, format_speed_result,
    parse_hotkey_combo, format_hotkey_combo, DEFAULT_RETRANSCRIBE_HOTKEY
)

logger = logging.getLogger("FreeFlow.Settings")


class NoScrollComboBox(QComboBox):
    """
    QComboBox that ignores mouse wheel scrolling when closed.
    Prevents unintended setting changes when scrolling through preferences pages.
    """
    def wheelEvent(self, event):
        view = self.view()
        if view and view.isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()


class SettingsDialog(QDialog):
    """Tabbed Preferences Dialog for FreeFlow."""

    settings_saved = pyqtSignal(object) if QDialog is not None else None

    def __init__(
        self,
        config: AppConfig,
        parent=None,
        model_backend=None,
        catalog=None,
        hardware=None,
        recommendation=None,
    ):
        super().__init__(parent)
        self.config = config
        self._model_backend = model_backend
        self._catalog = catalog
        self._hardware = hardware
        self._recommendation = recommendation

        self.setWindowTitle("FreeFlow Preferences")
        self.resize(640, 640)
        self.setMinimumSize(560, 480)
        self.setStyleSheet(get_application_stylesheet())

        main_layout = QVBoxLayout(self)

        self.tabs = QTabWidget(self)
        main_layout.addWidget(self.tabs)

        # Tab 1: General & Hotkey
        self.tab_general = QWidget()
        self._setup_general_tab()
        self.tabs.addTab(self.tab_general, "General && Hotkeys")

        # Tab 2: Speech & AI Models
        self.tab_ai = QWidget()
        self._setup_ai_tab()
        self.tabs.addTab(self.tab_ai, "AI && Audio")

        # Tab 3: Offline Engine & Model Manager
        self.tab_engine = QWidget()
        self._setup_engine_tab()
        self.tabs.addTab(self.tab_engine, "Offline && Models")

        # Tab 4: Output & Recording
        self.tab_output = QWidget()
        self._setup_output_tab()
        self.tabs.addTab(self.tab_output, "Output && Recording")

        # Tab 5: About
        self.tab_about = QWidget()
        self._setup_about_tab()
        self.tabs.addTab(self.tab_about, "About && Help")

        # Keep the output conversion hint in sync with the API key field
        self.output_section.set_has_api_key(bool(self.input_api_key.text().strip()))
        self.input_api_key.textChanged.connect(
            lambda text: self.output_section.set_has_api_key(bool(text.strip()))
        )

        # Bottom Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("Save & Apply")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._save_settings)
        btn_layout.addWidget(self.btn_save)

        main_layout.addLayout(btn_layout)

    def _setup_general_tab(self):
        layout = QVBoxLayout(self.tab_general)

        # 1. Groq API Key Group
        api_group = QGroupBox("Groq Cloud API Key")
        api_layout = QVBoxLayout(api_group)

        key_row = QHBoxLayout()
        self.input_api_key = QLineEdit()
        self.input_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_api_key.setText(self.config.groq_api_key)
        self.input_api_key.setPlaceholderText("gsk_...")
        key_row.addWidget(self.input_api_key)

        self.btn_show_key = QPushButton("Show")
        self.btn_show_key.setFixedWidth(65)
        self.btn_show_key.clicked.connect(self._toggle_show_api_key)
        key_row.addWidget(self.btn_show_key)

        self.btn_test_key = QPushButton("Test Connection")
        self.btn_test_key.clicked.connect(self._test_groq_connection)
        key_row.addWidget(self.btn_test_key)

        api_layout.addLayout(key_row)
        hint_label = QLabel("<small>Free API keys can be obtained instantly from <a href='https://console.groq.com'>console.groq.com</a></small>")
        hint_label.setOpenExternalLinks(True)
        api_layout.addWidget(hint_label)
        layout.addWidget(api_group)

        # 2. Hotkey Configuration Group
        hotkey_group = QGroupBox("Global Hotkey Configuration")
        form = QFormLayout(hotkey_group)

        self.shortcut_recorder = ShortcutRecorderWidget(
            modifier=self.config.hotkey_modifier,
            key=self.config.hotkey_key,
            parent=self
        )
        form.addRow("Shortcut:", self.shortcut_recorder)

        # Mode Selection
        mode_layout = QVBoxLayout()
        self.radio_toggle = QRadioButton("Toggle Mode (Press once to start, press again to stop)")
        self.radio_hold = QRadioButton("Hold-to-Talk (Hold key while speaking, release to transcribe)")

        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.radio_toggle)
        self.mode_group.addButton(self.radio_hold)

        if self.config.hotkey_mode == "hold":
            self.radio_hold.setChecked(True)
        else:
            self.radio_toggle.setChecked(True)

        mode_layout.addWidget(self.radio_toggle)
        mode_layout.addWidget(self.radio_hold)
        form.addRow("Recording Mode:", mode_layout)

        layout.addWidget(hotkey_group)

        # 3. System Feedback & Autostart
        sys_group = QGroupBox("System & Interface")
        sys_layout = QVBoxLayout(sys_group)

        self.chk_hud = QCheckBox("Show floating waveform HUD overlay during recording")
        self.chk_hud.setChecked(self.config.show_hud)
        sys_layout.addWidget(self.chk_hud)

        self.chk_notify = QCheckBox("Show desktop notifications (notify-send)")
        self.chk_notify.setChecked(self.config.enable_notifications)
        sys_layout.addWidget(self.chk_notify)

        self.chk_autostart = QCheckBox("Start FreeFlow automatically on system login")
        self.chk_autostart.setChecked(self.config.autostart)
        sys_layout.addWidget(self.chk_autostart)

        self.chk_start_minimized = QCheckBox("Start minimized to system tray on boot")
        self.chk_start_minimized.setChecked(self.config.start_minimized)
        sys_layout.addWidget(self.chk_start_minimized)

        self.chk_close_to_tray = QCheckBox("Closing window hides to tray instead of quitting")
        self.chk_close_to_tray.setChecked(self.config.close_to_tray)
        sys_layout.addWidget(self.chk_close_to_tray)

        layout.addWidget(sys_group)

        # 4. Software Updates
        update_group = QGroupBox("Software Updates")
        update_layout = QVBoxLayout(update_group)

        self.chk_updates = QCheckBox("Automatically check for updates on startup")
        self.chk_updates.setChecked(self.config.check_updates_on_startup)
        update_layout.addWidget(self.chk_updates)

        mode_box = QVBoxLayout()
        mode_box.setContentsMargins(16, 2, 0, 4)
        mode_box.setSpacing(4)
        self.radio_update_auto = QRadioButton("Auto-update: Download in background and prompt to restart the app")
        self.radio_update_ask = QRadioButton("Ask before updating: Show notification when update is available")

        self.update_mode_group = QButtonGroup(self)
        self.update_mode_group.addButton(self.radio_update_auto)
        self.update_mode_group.addButton(self.radio_update_ask)

        if self.config.auto_update_mode == "auto":
            self.radio_update_auto.setChecked(True)
        else:
            self.radio_update_ask.setChecked(True)

        mode_box.addWidget(self.radio_update_auto)
        mode_box.addWidget(self.radio_update_ask)
        update_layout.addLayout(mode_box)

        # Update check action row
        check_row = QHBoxLayout()
        lbl_version = QLabel(f"Installed: <b>v{APP_VERSION}</b>")
        check_row.addWidget(lbl_version)
        check_row.addSpacing(10)

        self.lbl_update_status = QLabel("")
        self.lbl_update_status.setStyleSheet("color: #8a8f98; font-size: 12px;")
        check_row.addWidget(self.lbl_update_status, 1)

        self.btn_check_updates = QPushButton("Check for Updates")
        self.btn_check_updates.clicked.connect(self._check_for_updates)
        check_row.addWidget(self.btn_check_updates)
        update_layout.addLayout(check_row)

        layout.addWidget(update_group)
        layout.addStretch()

    def _setup_ai_tab(self):
        layout = QVBoxLayout(self.tab_ai)
        form = QFormLayout()

        # Microphone Device Selection
        mic_layout = QHBoxLayout()
        self.combo_device = NoScrollComboBox()
        self.btn_refresh_mics = QPushButton("Refresh")
        self.btn_refresh_mics.setFixedWidth(75)
        self.btn_refresh_mics.clicked.connect(self._populate_audio_devices)
        mic_layout.addWidget(self.combo_device, 1)
        mic_layout.addWidget(self.btn_refresh_mics)
        form.addRow("Microphone:", mic_layout)
        self._populate_audio_devices()

        # Whisper Model
        self.combo_whisper = NoScrollComboBox()
        self.combo_whisper.addItem("whisper-large-v3 (Highest Accuracy, Multilingual)", "whisper-large-v3")
        self.combo_whisper.addItem("whisper-large-v3-turbo (Fast & Accurate)", "whisper-large-v3-turbo")
        self.combo_whisper.addItem("distil-whisper-large-v3-en (Ultra-fast English)", "distil-whisper-large-v3-en")
        w_idx = self.combo_whisper.findData(self.config.transcription_model)
        if w_idx >= 0:
            self.combo_whisper.setCurrentIndex(w_idx)
        form.addRow("Speech Model:", self.combo_whisper)

        # Sample Rate
        self.combo_rate = NoScrollComboBox()
        self.combo_rate.addItem("16000 Hz (Optimal for Whisper)", 16000)
        self.combo_rate.addItem("44100 Hz (CD Quality)", 44100)
        r_idx = self.combo_rate.findData(self.config.sample_rate)
        if r_idx >= 0:
            self.combo_rate.setCurrentIndex(r_idx)
        form.addRow("Audio Sample Rate:", self.combo_rate)

        # Injection Delay
        self.spin_delay = QDoubleSpinBox()
        self.spin_delay.setRange(0.05, 1.0)
        self.spin_delay.setSingleStep(0.05)
        self.spin_delay.setValue(self.config.inject_delay)
        self.spin_delay.setSuffix(" sec")
        form.addRow("Text Injection Delay:", self.spin_delay)

        layout.addLayout(form)

        # LLM Formatting Box
        llm_group = QGroupBox("LLM Post-Processing (Grammar & Filler-Word Removal)")
        llm_layout = QVBoxLayout(llm_group)

        self.chk_format = QCheckBox("Enable Llama 3 formatting")
        self.chk_format.setChecked(self.config.format_text)
        self.chk_format.toggled.connect(self._on_format_toggled)
        llm_layout.addWidget(self.chk_format)

        form_llm = QFormLayout()
        self.combo_llm = NoScrollComboBox()
        self.combo_llm.addItem("openai/gpt-oss-20b (Recommended, Ultra-Fast)", "openai/gpt-oss-20b")
        self.combo_llm.addItem("qwen/qwen3.8-27b (Fast & Precise)", "qwen/qwen3.8-27b")
        self.combo_llm.addItem("openai/gpt-oss-120b (Comprehensive)", "openai/gpt-oss-120b")
        self.combo_llm.addItem("llama-3.1-8b-instant (Meta Llama 3.1)", "llama-3.1-8b-instant")
        self.combo_llm.addItem("llama3-8b-8192 (Legacy)", "llama3-8b-8192")
        l_idx = self.combo_llm.findData(self.config.format_model)
        if l_idx >= 0:
            self.combo_llm.setCurrentIndex(l_idx)
        else:
            self.combo_llm.addItem(self.config.format_model, self.config.format_model)
            self.combo_llm.setCurrentIndex(self.combo_llm.count() - 1)
        form_llm.addRow("Formatting Model:", self.combo_llm)

        self.btn_fetch_models = QPushButton("Fetch Available Models from Account")
        self.btn_fetch_models.clicked.connect(self._fetch_account_models)
        form_llm.addRow("", self.btn_fetch_models)

        self.txt_prompt = QTextEdit()
        self.txt_prompt.setPlainText(self.config.system_prompt)
        self.txt_prompt.setMaximumHeight(90)
        form_llm.addRow("Prompt:", self.txt_prompt)

        llm_layout.addLayout(form_llm)
        layout.addWidget(llm_group)

        self._on_format_toggled(self.config.format_text)
        layout.addStretch()

    def _setup_engine_tab(self):
        outer = QVBoxLayout(self.tab_engine)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(SPACE_MD, SPACE_MD, SPACE_MD, SPACE_MD)
        layout.setSpacing(SPACE_MD)

        self.engine_section = EngineSection(
            self.config,
            hardware=self._hardware,
            recommendation=self._recommendation,
            catalog=self._catalog,
            parent=self,
        )
        layout.addWidget(self.engine_section)

        self.models_section = ModelsSection(
            self.config,
            catalog=self._catalog,
            backend=self._model_backend,
            recommended_id=self.engine_section.recommended_id,
            parent=self,
        )
        layout.addWidget(self.models_section)
        try:
            self.engine_section.recommendation_changed.connect(
                lambda rec: self.models_section.set_recommended(rec.get("id", ""))
            )
        except Exception:
            pass

        layout.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _setup_output_tab(self):
        outer = QVBoxLayout(self.tab_output)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(SPACE_MD, SPACE_MD, SPACE_MD, SPACE_MD)
        layout.setSpacing(SPACE_MD)

        self.output_section = OutputSection(self.config, parent=self)
        layout.addWidget(self.output_section)

        self.recording_section = RecordingSection(self.config, parent=self)
        layout.addWidget(self.recording_section)

        self.output_section.output_style_changed.connect(self._on_output_style_changed)
        layout.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _on_output_style_changed(self, style: str):
        rec = get_recommendation(
            self.config,
            hardware=self._hardware,
            catalog=self._catalog,
            output_style=style,
        )
        self.engine_section.set_recommendation(rec)
        self.models_section.set_recommended(rec["id"])

    def _setup_about_tab(self):
        layout = QVBoxLayout(self.tab_about)

        info = QLabel(
            "<h2>FreeFlow for Linux</h2>"
            "<p>A lightning-fast, privacy-first voice-to-text dictation application for Linux desktops.</p>"
            "<p><b>How to use:</b></p>"
            "<ol>"
            "<li>Place cursor into any application (browser, terminal, editor).</li>"
            "<li>Press your configured hotkey (default: <b>Alt + R</b>).</li>"
            "<li>Speak clearly into your microphone while the floating HUD pulses.</li>"
            "<li>Press the hotkey again (in Toggle mode) or release it (in Hold mode).</li>"
            "<li>The transcribed, formatted text is instantly injected at your cursor position!</li>"
            "</ol>"
            "<p><b>Display Server Notes:</b></p>"
            "<ul>"
            "<li><b>Wayland:</b> Requires <code>wtype</code> and <code>wl-clipboard</code> for injection.</li>"
            "<li><b>X11:</b> Requires <code>xdotool</code> and <code>xclip</code> for injection.</li>"
            "<li><b>Global Inputs:</b> Requires your user account in the <code>input</code> group.</li>"
            "</ul>"
        )
        info.setWordWrap(True)
        info.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(info)
        layout.addStretch()

    def _toggle_show_api_key(self):
        if self.input_api_key.echoMode() == QLineEdit.EchoMode.Password:
            self.input_api_key.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_show_key.setText("Hide")
        else:
            self.input_api_key.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_show_key.setText("Show")

    def _fetch_account_models(self):
        """Query Groq API for all models enabled on user's API key and refresh dropdowns."""
        key = self.input_api_key.text().strip()
        if not key:
            QMessageBox.warning(self, "Fetch Models", "Please enter your Groq API key first.")
            return

        from groq import Groq
        try:
            client = Groq(api_key=key)
            models = client.models.list()
            chat_models = []
            whisper_models = []

            for m in models.data:
                mid = m.id.lower()
                if "whisper" in mid:
                    whisper_models.append(m.id)
                elif not any(x in mid for x in ["guard", "moderation", "tts", "embedding"]):
                    chat_models.append(m.id)

            if chat_models:
                self.combo_llm.clear()
                for m in sorted(chat_models):
                    self.combo_llm.addItem(m, m)

            if whisper_models:
                self.combo_whisper.clear()
                for m in sorted(whisper_models):
                    self.combo_whisper.addItem(m, m)

            QMessageBox.information(
                self,
                "Models Fetched",
                f"Successfully loaded {len(chat_models)} chat models and {len(whisper_models)} speech models from your Groq account."
            )
        except Exception as e:
            QMessageBox.warning(self, "Fetch Failed", f"Could not fetch models: {e}")

    def _test_groq_connection(self):
        key = self.input_api_key.text().strip()
        service = GroqService(key)
        self.btn_test_key.setEnabled(False)
        self.btn_test_key.setText("Connecting...")

        try:
            success, msg = service.test_connection()
            if success:
                QMessageBox.information(self, "Groq Connection", msg)
            else:
                QMessageBox.warning(self, "Groq Connection", msg)
        finally:
            self.btn_test_key.setEnabled(True)
            self.btn_test_key.setText("Test Connection")

    def _on_format_toggled(self, checked: bool):
        self.combo_llm.setEnabled(checked)
        self.txt_prompt.setEnabled(checked)

    def _populate_audio_devices(self):
        """Query connected microphones and populate the device selector dropdown."""
        curr_device = self.config.audio_device
        self.combo_device.clear()
        self.combo_device.addItem("System Default Microphone", "")
        
        devices = list_input_devices()
        selected_idx = 0
        for i, dev in enumerate(devices):
            display = f"{dev['name']} ({dev['channels']} ch)"
            if dev.get('default'):
                display += " [Default]"
            self.combo_device.addItem(display, dev['name'])
            if curr_device and curr_device.strip() == dev['name'].strip():
                selected_idx = i + 1

        self.combo_device.setCurrentIndex(selected_idx)

    def _check_for_updates(self):
        """Initiate manual update check."""
        self.btn_check_updates.setEnabled(False)
        self.lbl_update_status.setText("Checking GitHub...")
        self.lbl_update_status.setStyleSheet("color: #8a8f98; font-size: 12px;")

        self._settings_updater = UpdateManager(APP_VERSION, self)
        self._settings_updater.update_available.connect(self._on_settings_update_available)
        self._settings_updater.up_to_date.connect(self._on_settings_up_to_date)
        self._settings_updater.check_error.connect(self._on_settings_check_error)
        self._settings_updater.check_for_updates()

    def _on_settings_update_available(self, tag: str, notes: str, asset: dict):
        self.btn_check_updates.setEnabled(True)
        self.lbl_update_status.setText(f"Update {tag} is available!")
        self.lbl_update_status.setStyleSheet("color: #10b981; font-weight: 600; font-size: 12px;")
        
        ans = QMessageBox.question(
            self,
            "FreeFlow Update Available",
            f"A newer version ({tag}) of FreeFlow is available!\n\n"
            f"Would you like to download and install this update automatically now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._start_update_download(self._settings_updater)

    def _on_settings_up_to_date(self):
        self.btn_check_updates.setEnabled(True)
        self.lbl_update_status.setText("FreeFlow is up to date.")
        self.lbl_update_status.setStyleSheet("color: #8a8f98; font-size: 12px;")

    def _on_settings_check_error(self, err: str):
        self.btn_check_updates.setEnabled(True)
        self.lbl_update_status.setText("Could not reach GitHub.")
        self.lbl_update_status.setStyleSheet("color: #ef4444; font-size: 12px;")

    def _start_update_download(self, updater: UpdateManager):
        self.lbl_update_status.setText("Downloading update...")
        self.btn_check_updates.setEnabled(False)
        updater.download_progress.connect(lambda pct: self.lbl_update_status.setText(f"Downloading: {pct}%"))
        updater.download_finished.connect(lambda path: self._on_download_ready(updater))
        updater.download_error.connect(lambda err: self._on_download_err(err))
        updater.start_download()

    def _on_download_ready(self, updater: UpdateManager):
        self.lbl_update_status.setText("Update ready. Restarting...")
        ans = QMessageBox.information(
            self,
            "Update Ready",
            "Update downloaded successfully! The FreeFlow app will now restart to apply changes.",
            QMessageBox.StandardButton.Ok
        )
        updater.apply_update_and_restart()

    def _on_download_err(self, err: str):
        self.btn_check_updates.setEnabled(True)
        self.lbl_update_status.setText("Download failed.")
        self.lbl_update_status.setStyleSheet("color: #ef4444; font-size: 12px;")
        QMessageBox.warning(self, "Update Error", f"Failed to download update:\n{err}")

    def _save_settings(self):
        """Save form data into config and persist to disk."""
        self.config.groq_api_key = self.input_api_key.text().strip()
        self.config.hotkey_modifier = self.shortcut_recorder.modifier
        self.config.hotkey_key = self.shortcut_recorder.key
        self.config.hotkey_mode = "hold" if self.radio_hold.isChecked() else "toggle"

        self.config.show_hud = self.chk_hud.isChecked()
        self.config.enable_notifications = self.chk_notify.isChecked()
        
        # Handle autostart and minimize on boot
        self.config.autostart = self.chk_autostart.isChecked()
        self.config.start_minimized = self.chk_start_minimized.isChecked()
        self.config.close_to_tray = self.chk_close_to_tray.isChecked()
        set_autostart(self.config.autostart, self.config.start_minimized)

        # Handle audio device
        self.config.audio_device = self.combo_device.currentData() or None

        # Handle update preferences
        self.config.check_updates_on_startup = self.chk_updates.isChecked()
        self.config.auto_update_mode = "auto" if self.radio_update_auto.isChecked() else "ask"

        self.config.transcription_model = self.combo_whisper.currentData()
        self.config.sample_rate = int(self.combo_rate.currentData())
        self.config.inject_delay = float(self.spin_delay.value())

        self.config.format_text = self.chk_format.isChecked()
        self.config.format_model = self.combo_llm.currentData()
        self.config.system_prompt = self.txt_prompt.toPlainText().strip()

        # Engine, models, output and recording sections
        self.output_section.apply_to_config(self.config)
        self.recording_section.apply_to_config(self.config)
        self.engine_section.apply_to_config(self.config)
        self.models_section.apply_to_config(self.config)

        # Persist to QSettings
        self.config.save()

        if self.settings_saved:
            self.settings_saved.emit(self.config)

        self.accept()


# ==============================================================================
# Engine, Model Manager, Output & Recording Sections
# ==============================================================================
class ElidedLabel(QLabel):
    """Single-line label that elides long text cleanly when resized."""

    def __init__(self, text: str = "", parent=None, mode=Qt.TextElideMode.ElideRight):
        super().__init__(parent)
        self._full_text = text or ""
        self._elide_mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self._apply_elide()

    def setFullText(self, text: str):
        self._full_text = text or ""
        self._apply_elide()

    def fullText(self) -> str:
        return self._full_text

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self):
        width = self.width() if self.width() > 10 else 320
        elided = self.fontMetrics().elidedText(self._full_text, self._elide_mode, width)
        super().setText(elided)


class SectionCard(QFrame):
    """Settings section card using the same header style as the Hub settings page."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("SurfaceCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACE_XL, SPACE_LG, SPACE_XL, SPACE_LG)
        outer.setSpacing(SPACE_MD)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("SectionTitle")
        outer.addWidget(self.title_label)

        self.body = QVBoxLayout()
        self.body.setSpacing(SPACE_SM)
        outer.addLayout(self.body)


def _repolish(widget):
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


class EngineInstallStatusBar(QWidget):
    """Shows the automatic speech engine install state with retry and restart."""

    def __init__(self, controller=None, parent=None):
        super().__init__(parent)
        self.controller = controller if controller is not None else get_install_controller()
        self._state = ""

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACE_SM)

        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("HelperText")
        self.lbl_status.setWordWrap(True)
        row.addWidget(self.lbl_status, 1)

        self.btn_retry = QPushButton("Try again")
        self.btn_retry.setObjectName("GhostAction")
        self.btn_retry.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_retry.clicked.connect(self._on_retry)
        row.addWidget(self.btn_retry)

        self.btn_restart = QPushButton("Restart FreeFlow")
        self.btn_restart.setObjectName("GhostAction")
        self.btn_restart.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_restart.clicked.connect(self._on_restart)
        row.addWidget(self.btn_restart)

        signal = getattr(self.controller, "state_changed", None) if self.controller is not None else None
        if signal is not None:
            try:
                signal.connect(self.apply_state)
            except Exception:
                pass
        self.refresh()

    def refresh(self):
        try:
            state, message, needs_restart = self.controller.current_state()
        except Exception:
            state, message, needs_restart = "not_installed", "", False
        self.apply_state(state, message, needs_restart)

    def apply_state(self, state: str, message: str, needs_restart: bool = False):
        self._state = str(state or "")
        self.lbl_status.setText(str(message or ""))
        is_error = self._state == ENGINE_STATE_ERROR
        self.btn_retry.setVisible(is_error)
        self.btn_restart.setVisible(bool(needs_restart))
        if self._state == ENGINE_STATE_INSTALLED:
            color = ACCENT_GREEN
        elif is_error:
            color = ACCENT_RED
        else:
            color = TEXT_SECONDARY
        self.lbl_status.setStyleSheet(f"color: {color}; font-size: 12px;")

    def _on_retry(self):
        try:
            self.controller.retry()
        except Exception:
            pass

    def _on_restart(self):
        restart_application()


class ModelRow(QFrame):
    """One model row: name, size, recommended badge, status, progress and one action button."""

    action_requested = pyqtSignal(str, str)

    def __init__(self, model: dict, parent=None):
        super().__init__(parent)
        self.model = dict(model or {})
        self.model_id = str(self.model.get("id", "") or "")
        self.state = NOT_DOWNLOADED
        self.progress = 0
        self.selected = False
        self.recommended = False
        self.error_message = ""

        self.setObjectName("ModelRow")
        self.setProperty("selected", False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACE_MD, SPACE_MD, SPACE_MD, SPACE_MD)
        layout.setSpacing(SPACE_SM)

        top = QHBoxLayout()
        top.setSpacing(SPACE_SM)

        left = QVBoxLayout()
        left.setSpacing(SPACE_XS)
        name_row = QHBoxLayout()
        name_row.setSpacing(SPACE_SM)

        self.lbl_name = QLabel(str(self.model.get("name") or self.model_id))
        self.lbl_name.setObjectName("ModelName")
        name_row.addWidget(self.lbl_name)

        self.lbl_badge = QLabel("Recommended")
        self.lbl_badge.setObjectName("BadgeRecommended")
        self.lbl_badge.setVisible(False)
        name_row.addWidget(self.lbl_badge)
        name_row.addStretch()
        left.addLayout(name_row)

        sub_parts = [p for p in (str(self.model.get("size", "") or "").strip(),
                                 str(self.model.get("notes", "") or "").strip()) if p]
        self.lbl_sub = ElidedLabel("  •  ".join(sub_parts))
        self.lbl_sub.setObjectName("MutedText")
        left.addWidget(self.lbl_sub)
        top.addLayout(left, 1)

        right = QHBoxLayout()
        right.setSpacing(SPACE_SM)
        self.lbl_status = QLabel("Not downloaded")
        self.lbl_status.setObjectName("StatusMuted")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        right.addWidget(self.lbl_status)

        self.btn_action = QPushButton("Download")
        self.btn_action.setObjectName("GhostAction")
        self.btn_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_action.setMinimumWidth(84)
        self.btn_action.clicked.connect(self._on_action_clicked)
        right.addWidget(self.btn_action)
        top.addLayout(right)
        layout.addLayout(top)

        self.lbl_error = ElidedLabel("")
        self.lbl_error.setObjectName("StatusError")
        self.lbl_error.setVisible(False)
        layout.addWidget(self.lbl_error)

        self.progress_row = QWidget()
        prow = QHBoxLayout(self.progress_row)
        prow.setContentsMargins(0, 0, 0, 0)
        prow.setSpacing(SPACE_SM)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("ModelProgress")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(PROGRESS_HEIGHT)
        prow.addWidget(self.progress_bar, 1)
        self.lbl_percent = QLabel("0%")
        self.lbl_percent.setObjectName("MutedText")
        self.lbl_percent.setMinimumWidth(36)
        self.lbl_percent.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        prow.addWidget(self.lbl_percent)
        layout.addWidget(self.progress_row)
        self.progress_row.setVisible(False)

        self._apply_state()

    def _set_object_name(self, widget, name: str):
        if widget.objectName() != name:
            widget.setObjectName(name)
            _repolish(widget)

    def _on_action_clicked(self):
        action = self._action_name()
        if action and self.action_requested:
            self.action_requested.emit(self.model_id, action)

    def _action_name(self) -> str:
        if self.state == DOWNLOADING:
            return "cancel"
        if self.state == READY:
            return "select" if not self.selected else "delete"
        return "download"

    def set_state(self, state: str, progress=None, error=None):
        self.state = normalize_state(state)
        if progress is not None:
            try:
                self.progress = max(0, min(100, int(round(float(progress)))))
            except (TypeError, ValueError):
                self.progress = 0
        if error is not None:
            self.error_message = str(error or "")
        elif self.state != ERROR:
            self.error_message = ""
        self._apply_state()

    def set_selected(self, selected: bool):
        self.selected = bool(selected)
        self._apply_state()

    def set_recommended(self, recommended: bool):
        self.recommended = bool(recommended)
        self.lbl_badge.setVisible(self.recommended)

    def _apply_state(self):
        is_selected = bool(self.selected and self.state == READY)
        if bool(self.property("selected")) != is_selected:
            self.setProperty("selected", is_selected)
            _repolish(self)

        if self.state == DOWNLOADING:
            status_text, status_obj, action_text, action_obj = "Downloading", "StatusActive", "Cancel", "GhostAction"
        elif self.state == READY:
            if is_selected:
                status_text, status_obj, action_text, action_obj = "Selected", "StatusSelected", "Delete", "DangerAction"
            else:
                status_text, status_obj, action_text, action_obj = "Ready", "StatusReady", "Select", "GhostAction"
        elif self.state == ERROR:
            status_text, status_obj, action_text, action_obj = "Download failed", "StatusError", "Download", "GhostAction"
        elif self.state == CANCELLED:
            status_text, status_obj, action_text, action_obj = "Cancelled", "StatusMuted", "Download", "GhostAction"
        else:
            status_text, status_obj, action_text, action_obj = "Not downloaded", "StatusMuted", "Download", "GhostAction"

        self.lbl_status.setText(status_text)
        self._set_object_name(self.lbl_status, status_obj)
        self.btn_action.setText(action_text)
        self._set_object_name(self.btn_action, action_obj)

        self.progress_row.setVisible(self.state == DOWNLOADING)
        if self.state == DOWNLOADING:
            pct = max(0, min(100, int(self.progress)))
            self.progress_bar.setValue(pct)
            self.lbl_percent.setText(f"{pct}%")

        self.lbl_error.setVisible(self.state == ERROR)
        if self.state == ERROR:
            self.lbl_error.setFullText(self.error_message or "Check your connection and try again.")


class ModelManagerWidget(QWidget):
    """Offline model list with download, cancel, delete and select controls."""

    selection_changed = pyqtSignal(str)
    changed = pyqtSignal()

    def __init__(self, config, catalog=None, backend=None, recommended_id=None, parent=None, install_controller=None):
        super().__init__(parent)
        self.config = config
        raw_catalog = catalog if catalog is not None else load_catalog()
        normalized = [normalize_model(item) for item in (raw_catalog or [])]
        normalized = [item for item in normalized if item.get("id")]
        if not normalized:
            normalized = [normalize_model(item) for item in load_catalog()]
        self.catalog = normalized
        self.backend = backend if backend is not None else CoreDownloadBackend()
        self.install_controller = (
            install_controller if install_controller is not None else get_install_controller()
        )
        signal = getattr(self.install_controller, "state_changed", None) if self.install_controller is not None else None
        if signal is not None:
            try:
                signal.connect(self._on_install_state_changed)
            except Exception:
                pass
        self.recommended_id = str(recommended_id or "")
        self._optimistic = {}

        valid_ids = [m["id"] for m in self.catalog]
        selected = str(getattr(config, "local_model", "") or "").strip()
        if not selected or selected not in valid_ids:
            selected = self.recommended_id if self.recommended_id in valid_ids else (valid_ids[0] if valid_ids else "")
        self._selected_id = selected

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_SM)

        self.rows = {}
        for model in self.catalog:
            row = ModelRow(model, self)
            row.set_recommended(model["id"] == self.recommended_id)
            row.action_requested.connect(self._on_row_action)
            layout.addWidget(row)
            self.rows[model["id"]] = row

        self.lbl_folder = ElidedLabel("", mode=Qt.TextElideMode.ElideMiddle)
        self.lbl_folder.setObjectName("MutedText")
        self.lbl_folder.setFullText(f"Models folder: {models_dir()}")
        layout.addWidget(self.lbl_folder)

        self.lbl_notice = QLabel("")
        self.lbl_notice.setObjectName("HelperText")
        self.lbl_notice.setWordWrap(True)
        self.lbl_notice.setVisible(False)
        layout.addWidget(self.lbl_notice)

        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._poll_states)

        self.refresh()

    def _backend_state(self, model_id: str) -> str:
        try:
            return normalize_state(self.backend.get_state(model_id))
        except Exception:
            return NOT_DOWNLOADED

    def _backend_progress(self, model_id: str) -> int:
        try:
            return int(self.backend.get_progress(model_id))
        except Exception:
            return 0

    def _backend_error(self, model_id: str) -> str:
        try:
            return str(self.backend.get_error(model_id) or "")
        except Exception:
            return ""

    def refresh(self):
        for model_id, row in self.rows.items():
            state = self._backend_state(model_id)
            progress = self._backend_progress(model_id)
            error = self._backend_error(model_id)
            optimistic = self._optimistic.get(model_id)
            if state == NOT_DOWNLOADED and row.state == DOWNLOADING and optimistic == DOWNLOADING:
                state = DOWNLOADING
                if progress <= 0:
                    progress = row.progress
            elif state != NOT_DOWNLOADED:
                self._optimistic.pop(model_id, None)

            row.set_state(
                state,
                progress=progress if state == DOWNLOADING else 0,
                error=error if state == ERROR else "",
            )
            row.set_selected(model_id == self._selected_id and state == READY)
        self._update_timer()

    def _update_timer(self):
        any_downloading = any(row.state == DOWNLOADING for row in self.rows.values())
        available = getattr(self.backend, "available", True)
        if any_downloading and available:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()

    def _poll_states(self):
        self.refresh()

    def _set_notice(self, text: str):
        self.lbl_notice.setText(text or "")
        self.lbl_notice.setVisible(bool(text))

    def _set_config_model(self, model_id: str):
        try:
            self.config.local_model = model_id
        except Exception:
            pass

    def _engine_ready(self) -> bool:
        if self.install_controller is None:
            return True
        try:
            state, _message, needs_restart = self.install_controller.current_state()
            return state == ENGINE_STATE_INSTALLED and not needs_restart
        except Exception:
            return True

    def _on_install_state_changed(self, state: str, message: str, needs_restart: bool):
        if state == ENGINE_STATE_ERROR:
            self._set_notice(message or "Could not install the speech engine. Try again.")
        elif state == ENGINE_STATE_INSTALLED and not needs_restart:
            if self.lbl_notice.text().startswith("Installing speech engine"):
                self._set_notice("")

    def _start_download(self, model_id: str, row):
        if row is None:
            return
        self._set_notice("")
        try:
            self.backend.download(model_id)
        except Exception as exc:
            row.set_state(ERROR, progress=0, error=str(exc).strip() or "Could not start the download.")
            return
        self._optimistic[model_id] = DOWNLOADING
        row.set_state(DOWNLOADING, progress=0, error="")
        self._update_timer()

    def _on_row_action(self, model_id: str, action: str):
        row = self.rows.get(model_id)
        if row is None:
            return
        self._set_notice("")

        if action == "download":
            if not getattr(self.backend, "available", True):
                row.set_state(ERROR, progress=0, error="Download is not available.")
                return
            if not self._engine_ready():
                self._set_notice("Installing speech engine. The download starts when it is ready.")
                try:
                    self.install_controller.ensure_installed(
                        then=lambda mid=model_id: self._start_download(mid, self.rows.get(mid))
                    )
                except Exception as exc:
                    row.set_state(
                        ERROR, progress=0,
                        error=str(exc).strip() or "Could not install the speech engine.",
                    )
                return
            self._start_download(model_id, row)

        elif action == "cancel":
            try:
                self.backend.cancel(model_id)
            except Exception as exc:
                self._set_notice(str(exc).strip() or "Could not cancel the download.")
            self._optimistic.pop(model_id, None)
            row.set_state(CANCELLED, progress=0, error="")

        elif action == "delete":
            try:
                self.backend.delete(model_id)
            except Exception as exc:
                self._set_notice(str(exc).strip() or "Could not delete the model.")
            self._optimistic.pop(model_id, None)
            row.set_state(NOT_DOWNLOADED, progress=0, error="")
            row.set_selected(False)
            if self._selected_id == model_id:
                self._selected_id = ""
                self._set_config_model("")
            if self.changed:
                self.changed.emit()

        elif action == "select":
            self._selected_id = model_id
            self._set_config_model(model_id)
            for mid, other in self.rows.items():
                other.set_selected(mid == model_id and other.state == READY)
            if self.selection_changed:
                self.selection_changed.emit(model_id)
            if self.changed:
                self.changed.emit()

        self._update_timer()

    def set_recommended(self, model_id: str):
        if not model_id:
            return
        old_recommended = self.recommended_id
        self.recommended_id = model_id
        for mid, row in self.rows.items():
            row.set_recommended(mid == model_id)
        config_model = str(getattr(self.config, "local_model", "") or "").strip()
        if model_id in self.rows and (not self._selected_id or self._selected_id == old_recommended or config_model == old_recommended):
            self._selected_id = model_id
            self._set_config_model(model_id)
            for mid, row in self.rows.items():
                row.set_selected(mid == model_id and row.state == READY)

    def selected_model_id(self) -> str:
        return self._selected_id

    def apply_to_config(self, config):
        if self._selected_id:
            try:
                config.local_model = self._selected_id
            except Exception:
                pass
        elif hasattr(config, "local_model"):
            config.local_model = ""


class ModelsSection(SectionCard):
    """Models settings section wrapping the model manager."""

    changed = pyqtSignal()
    selection_changed = pyqtSignal(str)

    def __init__(self, config, catalog=None, backend=None, recommended_id=None, parent=None, install_controller=None):
        super().__init__("Models", parent)
        self.manager = ModelManagerWidget(
            config,
            catalog=catalog,
            backend=backend,
            recommended_id=recommended_id,
            parent=self,
            install_controller=install_controller,
        )
        self.manager.changed.connect(self._on_manager_changed)
        self.manager.selection_changed.connect(self._on_manager_selection)
        self.body.addWidget(self.manager)

    def _on_manager_changed(self):
        if self.changed:
            self.changed.emit()

    def _on_manager_selection(self, model_id: str):
        if self.selection_changed:
            self.selection_changed.emit(model_id)

    def set_recommended(self, model_id: str):
        self.manager.set_recommended(model_id)

    def apply_to_config(self, config):
        self.manager.apply_to_config(config)


class EngineSection(SectionCard):
    """Engine settings section: Groq vs offline, recommendation reason and options."""

    changed = pyqtSignal()
    recommendation_changed = pyqtSignal(dict)

    def __init__(self, config, hardware=None, recommendation=None, catalog=None, parent=None, install_controller=None):
        super().__init__("Engine", parent)
        self.config = config
        self.install_controller = (
            install_controller if install_controller is not None else get_install_controller()
        )
        rec = recommendation if recommendation is not None else get_recommendation(
            config, hardware=hardware, catalog=catalog
        )
        self.recommended_id = rec.get("id", "")
        self.recommended_reason = rec.get("reason", "") or ""

        radio_row = QHBoxLayout()
        radio_row.setSpacing(SPACE_LG)
        self.radio_groq = QRadioButton("Groq (cloud)")
        self.radio_local = QRadioButton("Offline (local models)")
        self.engine_group = QButtonGroup(self)
        self.engine_group.addButton(self.radio_groq)
        self.engine_group.addButton(self.radio_local)
        if str(getattr(config, "engine", "groq") or "groq").lower() == "local":
            self.radio_local.setChecked(True)
        else:
            self.radio_groq.setChecked(True)
        radio_row.addWidget(self.radio_groq)
        radio_row.addWidget(self.radio_local)
        radio_row.addStretch()
        self.body.addLayout(radio_row)

        self.install_status = EngineInstallStatusBar(self.install_controller, self)
        self.body.addWidget(self.install_status)

        self.lbl_reason = QLabel(self.recommended_reason)
        self.lbl_reason.setObjectName("HelperText")
        self.lbl_reason.setWordWrap(True)
        self.body.addWidget(self.lbl_reason)

        self.chk_fallback = QCheckBox("Fall back to a local model when Groq fails")
        self.chk_fallback.setChecked(bool(getattr(config, "fallback_enabled", True)))
        self.body.addWidget(self.chk_fallback)

        self.chk_vad = QCheckBox("Skip silence with voice detection (VAD)")
        self.chk_vad.setChecked(bool(getattr(config, "vad_filter", True)))
        self.body.addWidget(self.chk_vad)

        self.radio_groq.toggled.connect(self._emit_changed)
        self.radio_local.toggled.connect(self._on_local_toggled)
        self.chk_fallback.toggled.connect(self._emit_changed)
        self.chk_vad.toggled.connect(self._emit_changed)

        signal = getattr(self.install_controller, "state_changed", None) if self.install_controller is not None else None
        if signal is not None:
            try:
                signal.connect(self._on_install_state_changed)
            except Exception:
                pass
        if self.radio_local.isChecked():
            self._ensure_engine_installed()

    def _on_install_state_changed(self, state: str, message: str, needs_restart: bool = False):
        if state == ENGINE_STATE_INSTALLED and not needs_restart:
            self.refresh_recommendation()

    def refresh_recommendation(self):
        try:
            rec = get_recommendation(self.config)
        except Exception:
            return
        if not isinstance(rec, dict) or not rec.get("id"):
            return
        self.set_recommendation(rec)
        if self.recommendation_changed:
            self.recommendation_changed.emit(rec)

    def _ensure_engine_installed(self):
        if self.install_controller is None:
            return
        try:
            self.install_controller.ensure_installed()
        except Exception:
            pass

    def _on_local_toggled(self, checked: bool):
        if checked:
            self._ensure_engine_installed()
        self._emit_changed()

    def _emit_changed(self, *_args):
        if self.changed:
            self.changed.emit()

    def selected_engine(self) -> str:
        return "local" if self.radio_local.isChecked() else "groq"

    def set_recommendation(self, recommendation: dict):
        self.recommended_id = str(recommendation.get("id", "") or self.recommended_id)
        self.recommended_reason = str(recommendation.get("reason", "") or "")
        self.lbl_reason.setText(self.recommended_reason)

    def apply_to_config(self, config):
        config.engine = self.selected_engine()
        config.fallback_enabled = self.chk_fallback.isChecked()
        config.vad_filter = self.chk_vad.isChecked()


class OutputSection(SectionCard):
    """Output style, conversion method line and custom vocabulary."""

    changed = pyqtSignal()
    output_style_changed = pyqtSignal(str)

    def __init__(self, config, parent=None):
        super().__init__("Output", parent)
        self.config = config
        self._has_api_key = bool(str(getattr(config, "groq_api_key", "") or "").strip())

        self.lbl_style = QLabel("Output style")
        self.lbl_style.setObjectName("FieldLabel")
        self.body.addWidget(self.lbl_style)

        self.combo_style = NoScrollComboBox()
        self.combo_style.addItem("Native script", "native")
        self.combo_style.addItem("Roman Urdu", "roman_urdu")
        self.combo_style.addItem("Hinglish", "hinglish")
        style_value = str(getattr(config, "output_style", "native") or "native")
        idx = self.combo_style.findData(style_value)
        self.combo_style.setCurrentIndex(idx if idx >= 0 else 0)
        self.body.addWidget(self.combo_style)

        self.lbl_method = QLabel("")
        self.lbl_method.setObjectName("HelperText")
        self.lbl_method.setWordWrap(True)
        self.body.addWidget(self.lbl_method)

        self.body.addSpacing(SPACE_SM)
        self.lbl_vocab = QLabel("Custom vocabulary")
        self.lbl_vocab.setObjectName("FieldLabel")
        self.body.addWidget(self.lbl_vocab)

        self.input_vocabulary = QLineEdit()
        self.input_vocabulary.setPlaceholderText("React, Supabase, Blender")
        vocab = getattr(config, "custom_vocabulary", "") or ""
        if isinstance(vocab, (list, tuple)):
            vocab = ", ".join(str(v) for v in vocab if str(v).strip())
        self.input_vocabulary.setText(str(vocab))
        self.body.addWidget(self.input_vocabulary)

        self.lbl_vocab_help = QLabel("Names and terms to spell correctly. Separate with commas.")
        self.lbl_vocab_help.setObjectName("HelperText")
        self.lbl_vocab_help.setWordWrap(True)
        self.body.addWidget(self.lbl_vocab_help)

        self.combo_style.currentIndexChanged.connect(self._on_style_changed)
        self.input_vocabulary.textChanged.connect(self._on_vocabulary_changed)
        self.refresh_method_line()

    def current_style(self) -> str:
        return self.combo_style.currentData() or "native"

    def refresh_method_line(self):
        self.lbl_method.setText(
            output_method_line(self.config, has_api_key=self._has_api_key, style=self.current_style())
        )

    def set_has_api_key(self, has_key: bool):
        self._has_api_key = bool(has_key)
        self.refresh_method_line()

    def _on_style_changed(self, *_args):
        self.refresh_method_line()
        if self.output_style_changed:
            self.output_style_changed.emit(self.current_style())
        self._emit_changed()

    def _on_vocabulary_changed(self, *_args):
        self._emit_changed()

    def _emit_changed(self, *_args):
        if self.changed:
            self.changed.emit()

    def apply_to_config(self, config):
        config.output_style = self.current_style()
        config.custom_vocabulary = self.input_vocabulary.text().strip()


class SpeedTestWorker(QThread):
    """Runs the optional model speed test off the UI thread."""

    result_ready = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, model_id: str, config=None, parent=None):
        super().__init__(parent)
        self.model_id = model_id
        self.config = config

    def run(self):
        try:
            result = run_speed_test(self.model_id, self.config)
            if result is None:
                self.failed.emit("Speed test is not available.")
            else:
                self.result_ready.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc).strip() or "Speed test failed.")


class RecordingSection(SectionCard):
    """Retranscribe hotkey, saved recording retention, light cleanup and speed test."""

    changed = pyqtSignal()

    def __init__(self, config, parent=None):
        super().__init__("Recording", parent)
        self.config = config
        self._speed_worker = None

        raw_hotkey = getattr(config, "retranscribe_hotkey", None)
        self._uses_evdev_hotkey = "KEY_" in str(raw_hotkey or "").upper()
        modifier, key, _ = parse_hotkey_combo(
            raw_hotkey if raw_hotkey is not None else DEFAULT_RETRANSCRIBE_HOTKEY
        )

        self.lbl_retry_hotkey = QLabel("Retranscribe hotkey")
        self.lbl_retry_hotkey.setObjectName("FieldLabel")
        self.body.addWidget(self.lbl_retry_hotkey)

        self.shortcut_recorder = ShortcutRecorderWidget(
            modifier=modifier,
            key=key,
            parent=self,
            reset_modifier="KEY_LEFTALT+KEY_LEFTSHIFT",
            reset_key="KEY_R",
            allow_multiple_modifiers=True,
        )
        self.shortcut_recorder.shortcut_changed.connect(self._on_retry_shortcut_changed)
        self.body.addWidget(self.shortcut_recorder)

        retention_row = QHBoxLayout()
        retention_row.setSpacing(SPACE_SM)
        lbl_retention = QLabel("Keep failed recordings for")
        lbl_retention.setObjectName("FieldLabel")
        self.spin_retention = QSpinBox()
        self.spin_retention.setRange(1, 720)
        try:
            retention = int(float(getattr(config, "recording_retention_hours", 24)))
        except (TypeError, ValueError):
            retention = 24
        self.spin_retention.setValue(max(1, min(720, retention)))
        self.spin_retention.setSuffix(" hours")
        self.spin_retention.setMinimumWidth(118)
        retention_row.addWidget(lbl_retention)
        retention_row.addWidget(self.spin_retention)
        retention_row.addStretch()
        self.body.addLayout(retention_row)

        self.chk_cleanup = QCheckBox("Light cleanup (remove filler words, fix capitalization)")
        self.chk_cleanup.setChecked(bool(getattr(config, "cleanup_enabled", False)))
        self.body.addWidget(self.chk_cleanup)

        self.body.addSpacing(SPACE_SM)
        speed_row = QHBoxLayout()
        speed_row.setSpacing(SPACE_MD)
        self.btn_test_speed = QPushButton("Test Speed")
        self.btn_test_speed.setObjectName("GhostAction")
        self.btn_test_speed.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_speed.clicked.connect(self._on_test_speed)
        speed_row.addWidget(self.btn_test_speed)

        self.lbl_speed_result = QLabel("")
        self.lbl_speed_result.setObjectName("HelperText")
        self.lbl_speed_result.setWordWrap(True)
        self.lbl_speed_result.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        speed_row.addWidget(self.lbl_speed_result, 1)
        self.body.addLayout(speed_row)

        self.spin_retention.valueChanged.connect(self._emit_changed)
        self.chk_cleanup.toggled.connect(self._emit_changed)

    def _emit_changed(self, *_args):
        if self.changed:
            self.changed.emit()

    def _on_retry_shortcut_changed(self, modifier: str, key: str):
        self._emit_changed()

    def _on_test_speed(self):
        if self._speed_worker is not None and self._speed_worker.isRunning():
            return
        model_id = str(getattr(self.config, "local_model", "") or "").strip()
        if not model_id:
            self.lbl_speed_result.setText("Select a model first.")
            return
        self.lbl_speed_result.setText("Testing…")
        self.btn_test_speed.setEnabled(False)
        self.btn_test_speed.setText("Testing…")
        worker = SpeedTestWorker(model_id, self.config, self)
        worker.result_ready.connect(self._on_speed_result)
        worker.failed.connect(self._on_speed_failed)
        self._speed_worker = worker
        worker.start()

    def _reset_speed_button(self):
        self.btn_test_speed.setEnabled(True)
        self.btn_test_speed.setText("Test Speed")

    def _on_speed_result(self, result):
        self.lbl_speed_result.setText(format_speed_result(result))
        self._reset_speed_button()

    def _on_speed_failed(self, message: str):
        self.lbl_speed_result.setText(message or "Speed test failed.")
        self._reset_speed_button()

    def apply_to_config(self, config):
        config.retranscribe_hotkey = format_hotkey_combo(
            self.shortcut_recorder.modifier,
            self.shortcut_recorder.key,
            self._uses_evdev_hotkey,
        )
        config.recording_retention_hours = int(self.spin_retention.value())
        config.cleanup_enabled = self.chk_cleanup.isChecked()
