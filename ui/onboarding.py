"""
FreeFlow First-Run Onboarding Wizard & Out of the Box Experience (OOBE)
========================================================================
Designed with a strict Raycast / Linear design aesthetic (taste-skill).
Features bespoke interactive step pills, tactile emerald primary buttons,
elevated dark secondary buttons, and instant feedback.
"""

import logging
import subprocess
from pathlib import Path
from typing import Optional, List

try:
    from PyQt6.QtCore import Qt, pyqtSignal, QUrl
    from PyQt6.QtGui import QColor, QFont, QDesktopServices, QCursor, QIcon
    from PyQt6.QtWidgets import (
        QDialog, QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget,
        QPushButton, QLabel, QLineEdit, QRadioButton, QButtonGroup,
        QCheckBox, QFrame, QMessageBox, QApplication, QComboBox,
        QSizePolicy
    )
except ImportError:
    class QDialog:
        pass
    def pyqtSignal(*args):
        return None

from core.config import AppConfig
from core.groq_client import GroqService
from core.platform import is_linux, is_macos, is_windows, get_platform, get_history_file
from core.autostart import set_autostart
from core.theme import (
    DARK_BACKGROUND, DARK_SURFACE, DARK_CARD, DARK_CARD_HOVER,
    DARK_CARD_BORDER, DARK_CARD_BORDER_HOVER, PRIMARY_BLUE,
    PRIMARY_BLUE_BG, INPUT_FOCUS_BG,
    ACCENT_GREEN, ACCENT_VIOLET, ACCENT_RED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_TERTIARY,
    SPACE_XS, SPACE_SM, SPACE_MD, SPACE_LG, SPACE_XL, SPACE_XXL,
    RADIUS_MD, RADIUS_LG, FONT_SIZE_TITLE, FONT_SIZE_CARD,
    FONT_SIZE_SECTION, FONT_SIZE_BODY, FONT_SIZE_SMALL, FONT_SIZE_MICRO, FONT_SIZE_BADGE
)
from ui.shortcut_recorder import ShortcutRecorderWidget
from ui.engine_ui import load_catalog, normalize_model, get_recommendation
from ui.engine_install import get_install_controller

logger = logging.getLogger("FreeFlow.Onboarding")


# ==============================================================================
# Bespoke Interactive Stepper Pill Button
# ==============================================================================
class StepPillButton(QPushButton):
    """
    Interactive segmented step pill button in the onboarding header.
    Shows completion checkmark, active glowing dot, or subtle inactive state.
    Allows user to click and jump directly between setup steps.
    """

    step_clicked = pyqtSignal(int) if QPushButton is not None else None

    def __init__(self, step_idx: int, label: str, parent=None):
        super().__init__(label, parent)
        self.step_idx = step_idx
        self.raw_label = label
        self.is_active = False
        self.is_completed = False
        self.setFixedHeight(32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: self.step_clicked.emit(self.step_idx) if self.step_clicked else None)
        self.update_style()

    def set_state(self, is_active: bool, is_completed: bool):
        self.is_active = is_active
        self.is_completed = is_completed
        self.update_style()

    def update_style(self):
        if self.is_active:
            self.setText(f"● {self.raw_label}")
            self.setStyleSheet(f"""
                QPushButton {{
                    background-color: #162438;
                    color: {PRIMARY_BLUE};
                    border: 1px solid {PRIMARY_BLUE};
                    border-radius: 16px;
                    padding: 4px 14px;
                    font-size: 12px;
                    font-weight: 600;
                    letter-spacing: -0.2px;
                }}
                QPushButton:hover {{
                    background-color: #1d314d;
                    border-color: #7ec5ff;
                }}
            """)
        elif self.is_completed:
            self.setText(self.raw_label)
            self.setStyleSheet(f"""
                QPushButton {{
                    background-color: {DARK_CARD};
                    color: {ACCENT_GREEN};
                    border: 1px solid {DARK_CARD_BORDER};
                    border-radius: 16px;
                    padding: 4px 12px;
                    font-size: 12px;
                    font-weight: 500;
                }}
                QPushButton:hover {{
                    background-color: {DARK_CARD_HOVER};
                    border-color: {DARK_CARD_BORDER_HOVER};
                }}
            """)
        else:
            self.setText(self.raw_label)
            self.setStyleSheet(f"""
                QPushButton {{
                    background-color: transparent;
                    color: {TEXT_TERTIARY};
                    border: 1px solid transparent;
                    border-radius: 16px;
                    padding: 4px 10px;
                    font-size: 12px;
                    font-weight: 500;
                }}
                QPushButton:hover {{
                    background-color: {DARK_CARD};
                    color: {TEXT_SECONDARY};
                }}
            """)


# ==============================================================================
# First-Run Onboarding Wizard Window
# ==============================================================================
class OnboardingWizard(QDialog):
    """
    First-Time Startup / Out-of-the-Box Experience Wizard for FreeFlow.
    Guides the user through connecting Groq, choosing hotkeys, and launch preferences.
    """

    wizard_completed = pyqtSignal(object) if QDialog is not None else None

    def __init__(self, config: AppConfig, parent=None, catalog=None, recommendation=None):
        super().__init__(parent)
        self.config = config
        self.current_step = 0

        # Engine choice and offline recommendation (computed defensively)
        self._engine = "local" if str(getattr(config, "engine", "groq") or "groq").lower() == "local" else "groq"
        if catalog is not None:
            self._catalog = [normalize_model(m) for m in catalog]
        else:
            self._catalog = load_catalog()
        self._catalog = [m for m in self._catalog if m.get("id")]
        if not self._catalog:
            self._catalog = [normalize_model(m) for m in load_catalog()]
        rec = recommendation if recommendation is not None else get_recommendation(config, catalog=self._catalog)
        self._recommended_id = str(rec.get("id", "") or "")
        valid_ids = [m["id"] for m in self._catalog]
        if self._recommended_id not in valid_ids:
            self._recommended_id = valid_ids[0] if valid_ids else "small"
        self._recommended_reason = str(rec.get("reason", "") or "")
        selected_model = str(getattr(config, "local_model", "") or "").strip()
        self._offline_selected_id = selected_model if selected_model in valid_ids else self._recommended_id

        self.setWindowTitle("Welcome to FreeFlow")
        self.setFixedSize(780, 600)
        self.setModal(True)

        assets_dir = Path(__file__).resolve().parent.parent / "assets"
        icon_path = assets_dir / "icon.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._apply_global_theme()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Top Header with Interactive Step Pills
        self.header = self._build_header()
        root.addWidget(self.header)

        # 2. Main Step Stack
        self.stack = QStackedWidget(self)
        self.step_welcome = self._build_step_welcome()
        self.step_choice = self._build_step_choice()
        self.step_engine = self._build_step_engine()
        self.step_offline = self._build_step_offline()
        self.step_shortcut = self._build_step_shortcut()
        self.step_finish = self._build_step_finish()

        self.stack.addWidget(self.step_welcome)   # 0
        self.stack.addWidget(self.step_choice)    # 1
        self.stack.addWidget(self.step_engine)    # 2 (Groq API key)
        self.stack.addWidget(self.step_offline)   # 3 (Offline model)
        self.stack.addWidget(self.step_shortcut)  # 4
        self.stack.addWidget(self.step_finish)    # 5
        root.addWidget(self.stack)

        # 3. Bottom Navigation Bar
        self.nav_bar = self._build_nav_bar()
        root.addWidget(self.nav_bar)

        self._update_step_state()

    def _apply_global_theme(self):
        """Obsidian pitch-black design tokens with robust selectors."""
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {DARK_BACKGROUND};
                color: {TEXT_PRIMARY};
                font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            }}
            QFrame#HeaderBar {{
                background-color: {DARK_SURFACE};
                border-bottom: 1px solid {DARK_CARD_BORDER};
            }}
            QFrame#NavBar {{
                background-color: {DARK_SURFACE};
                border-top: 1px solid {DARK_CARD_BORDER};
            }}
            QFrame#SurfaceCard, QFrame[surface="true"] {{
                background-color: {DARK_CARD};
                border: 1px solid {DARK_CARD_BORDER};
                border-radius: {RADIUS_LG}px;
            }}
            QLineEdit, QComboBox {{
                background-color: {DARK_CARD};
                color: {TEXT_PRIMARY};
                border: 1px solid {DARK_CARD_BORDER};
                border-radius: {RADIUS_MD}px;
                padding: 9px 12px;
                font-size: {FONT_SIZE_BODY}px;
                selection-background-color: {PRIMARY_BLUE};
                selection-color: #000000;
            }}
            QLineEdit:focus, QComboBox:focus {{
                border: 1px solid {PRIMARY_BLUE};
                background-color: {INPUT_FOCUS_BG};
            }}
            QLabel#BadgeRecommended {{
                background-color: {PRIMARY_BLUE_BG};
                color: {PRIMARY_BLUE};
                border: 1px solid {PRIMARY_BLUE};
                border-radius: {RADIUS_MD}px;
                padding: 1px 8px;
                font-size: {FONT_SIZE_BADGE}px;
                font-weight: 600;
            }}
            QLabel#HelperText {{
                font-size: {FONT_SIZE_SMALL}px;
                color: {TEXT_SECONDARY};
            }}
            QLabel#MutedText {{
                font-size: {FONT_SIZE_MICRO}px;
                color: {TEXT_TERTIARY};
            }}
            QCheckBox, QRadioButton {{
                color: {TEXT_SECONDARY};
                font-size: 13px;
                spacing: 8px;
            }}
            QCheckBox::indicator, QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                background-color: {DARK_CARD};
                border: 1px solid {DARK_CARD_BORDER};
                border-radius: 4px;
            }}
            QRadioButton::indicator {{
                border-radius: 8px;
            }}
            QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
                background-color: {PRIMARY_BLUE};
                border-color: {PRIMARY_BLUE};
            }}
        """)

    # --------------------------------------------------------------------------
    # Header & Interactive Stepper
    # --------------------------------------------------------------------------
    def _build_header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("HeaderBar")
        bar.setFixedHeight(68)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(32, 0, 32, 0)

        # Brand mark
        brand_box = QHBoxLayout()
        logo_lbl = QLabel()
        logo_path = Path(__file__).resolve().parent.parent / "assets" / "icon.png"
        if logo_path.exists():
            logo_lbl.setPixmap(QIcon(str(logo_path)).pixmap(24, 24))
            logo_lbl.setStyleSheet("margin-right: 6px;")
            brand_box.addWidget(logo_lbl)

        brand_title = QLabel("FreeFlow Setup")
        brand_title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {TEXT_PRIMARY}; letter-spacing: -0.3px;")
        brand_box.addWidget(brand_title)
        layout.addLayout(brand_box)

        layout.addStretch()

        # Step indicator pills (mapped to stack stages)
        self.step_buttons: List[StepPillButton] = []
        step_defs = [(0, "Welcome"), (1, "Speech Engine"), (4, "Shortcut"), (5, "Preferences")]
        stepper_box = QHBoxLayout()
        stepper_box.setSpacing(6)

        for i, (target_step, name) in enumerate(step_defs):
            if i > 0:
                arrow = QLabel("›")
                arrow.setStyleSheet(f"color: {TEXT_TERTIARY}; font-size: {FONT_SIZE_SECTION}px; margin: 0 2px;")
                stepper_box.addWidget(arrow)

            btn = StepPillButton(target_step, f"{i+1} {name}", self)
            btn.step_clicked.connect(self._jump_to_step)
            stepper_box.addWidget(btn)
            self.step_buttons.append(btn)

        layout.addLayout(stepper_box)
        return bar

    def _build_nav_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("NavBar")
        bar.setFixedHeight(72)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(32, 0, 32, 0)
        layout.setSpacing(12)

        self.btn_skip = QPushButton("Skip Setup")
        self.btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_skip.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {TEXT_TERTIARY};
                border: none;
                font-size: 12px;
                font-weight: 500;
                padding: 8px 14px;
                border-radius: 6px;
            }}
            QPushButton:hover {{
                color: {TEXT_PRIMARY};
                background-color: {DARK_CARD};
            }}
        """)
        self.btn_skip.clicked.connect(self._skip_wizard)
        layout.addWidget(self.btn_skip)

        layout.addStretch()

        self.btn_back = QPushButton("← Back")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setStyleSheet(f"""
            QPushButton {{
                background-color: {DARK_CARD};
                color: {TEXT_PRIMARY};
                border: 1px solid {DARK_CARD_BORDER};
                border-radius: 8px;
                padding: 10px 22px;
                font-size: 13px;
                font-weight: 500;
                min-width: 85px;
            }}
            QPushButton:hover {{
                background-color: {DARK_CARD_HOVER};
                border-color: {DARK_CARD_BORDER_HOVER};
                color: #ffffff;
            }}
            QPushButton:pressed {{
                background-color: #121216;
            }}
        """)
        self.btn_back.clicked.connect(self._on_back)
        layout.addWidget(self.btn_back)

        self.btn_next = QPushButton("Continue →")
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setStyleSheet(f"""
            QPushButton {{
                background-color: {PRIMARY_BLUE};
                color: #000000;
                border: 1px solid {PRIMARY_BLUE};
                border-radius: 8px;
                padding: 10px 24px;
                font-size: 13px;
                font-weight: 600;
                min-width: 140px;
            }}
            QPushButton:hover {{
                background-color: #7ec5ff;
                border-color: #7ec5ff;
                color: #000000;
            }}
            QPushButton:pressed {{
                background-color: #3b9fff;
                border-color: #3b9fff;
            }}
        """)
        self.btn_next.clicked.connect(self._on_next)
        layout.addWidget(self.btn_next)

        return bar

    def _sequence(self) -> List[int]:
        detail_step = 2 if self._engine == "groq" else 3
        return [0, 1, detail_step, 4, 5]

    def _stage_for_step(self, step: int) -> int:
        if step == 0:
            return 0
        if step in (1, 2, 3):
            return 1
        if step == 4:
            return 2
        return 3

    def _update_step_state(self):
        self.stack.setCurrentIndex(self.current_step)

        # Update step pills
        active_stage = self._stage_for_step(self.current_step)
        for btn in self.step_buttons:
            target_stage = self._stage_for_step(btn.step_idx)
            btn.set_state(is_active=(target_stage == active_stage), is_completed=(target_stage < active_stage))

        # Button states
        self.btn_back.setVisible(self.current_step > 0)
        if self.current_step == 5:
            self.btn_next.setText("Complete Setup")
            self.btn_skip.setVisible(False)
        else:
            self.btn_next.setText("Continue →")
            self.btn_skip.setVisible(True)

        if hasattr(self, "lbl_summary_engine"):
            self._refresh_summary_engine()
        if hasattr(self, "lbl_offline_model"):
            self._refresh_offline_labels()

    def _jump_to_step(self, step_idx: int):
        sequence = self._sequence()
        if step_idx not in sequence or self.current_step not in sequence:
            return
        current_pos = sequence.index(self.current_step)
        target_pos = sequence.index(step_idx)
        if target_pos <= current_pos or target_pos == current_pos + 1:
            self.current_step = step_idx
            self._update_step_state()

    def _on_back(self):
        sequence = self._sequence()
        if self.current_step in sequence:
            pos = sequence.index(self.current_step)
            if pos > 0:
                self.current_step = sequence[pos - 1]
        elif self.current_step > 0:
            self.current_step -= 1
        self._update_step_state()

    def _on_next(self):
        sequence = self._sequence()

        if self.current_step == 1:
            self._engine = "local" if self.radio_engine_offline.isChecked() else "groq"
            try:
                self.config.engine = self._engine
                if self._engine == "local":
                    self.config.local_model = self._offline_selected_id
            except Exception:
                pass

        # Validate current step before advancing
        elif self.current_step == 2 and self._engine == "groq":
            key = self.input_api_key.text().strip()
            if not key:
                ans = QMessageBox.question(
                    self, "Groq API Key Required",
                    "You haven't entered a Groq API key yet. FreeFlow requires a key for speech transcription.\n\n"
                    "Would you like to continue anyway and enter it later in Settings?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
            self.config.groq_api_key = key

        elif self.current_step == 3 and self._engine == "local":
            try:
                self.config.engine = "local"
                self.config.local_model = self._offline_selected_id
            except Exception:
                pass

        elif self.current_step == 4:
            self.config.hotkey_modifier = self.shortcut_widget.modifier
            self.config.hotkey_key = self.shortcut_widget.key
            self.config.hotkey_mode = "hold" if self.radio_hold.isChecked() else "toggle"
            self.config.show_hud = self.chk_show_hud.isChecked()

        elif self.current_step == 5:
            self._finish_onboarding()
            return

        if self.current_step in sequence:
            pos = sequence.index(self.current_step)
            if pos + 1 < len(sequence):
                self.current_step = sequence[pos + 1]
            else:
                self.current_step += 1
        else:
            self.current_step += 1
        self._update_step_state()

    def _skip_wizard(self):
        ans = QMessageBox.question(
            self, "Skip Setup",
            "Are you sure you want to exit setup? You can configure shortcuts and your API key later in Settings.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.config.first_run_completed = True
            self.config.save()
            self.accept()

    def _finish_onboarding(self):
        self.config.autostart = self.chk_autostart.isChecked()
        self.config.start_minimized = self.chk_start_minimized.isChecked()
        self.config.close_to_tray = self.chk_close_to_tray.isChecked()
        self.config.engine = self._engine
        if self._engine == "local":
            self.config.local_model = self._offline_selected_id
        self.config.first_run_completed = True

        set_autostart(self.config.autostart, self.config.start_minimized)

        self.config.save()
        logger.info("First-run onboarding completed successfully.")

        if self.wizard_completed:
            self.wizard_completed.emit(self.config)

        self.accept()

    # --------------------------------------------------------------------------
    # Step 2: Speech Engine Choice (Groq vs Offline)
    # --------------------------------------------------------------------------
    def _build_step_choice(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(SPACE_XXL + SPACE_SM, SPACE_XXL + SPACE_XS, SPACE_XXL + SPACE_SM, SPACE_XXL)
        layout.setSpacing(SPACE_LG)

        t = QLabel("Choose Your Speech Engine")
        t.setStyleSheet(f"font-size: {FONT_SIZE_TITLE}px; font-weight: 600; color: {TEXT_PRIMARY};")
        layout.addWidget(t)

        sub = QLabel("Pick how FreeFlow transcribes your speech. You can change this later in Settings.")
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: {FONT_SIZE_BODY}px; color: {TEXT_SECONDARY};")
        layout.addWidget(sub)

        self.bg_engine = QButtonGroup(self)
        self.radio_engine_groq = QRadioButton()
        self.radio_engine_offline = QRadioButton()
        self.bg_engine.addButton(self.radio_engine_groq)
        self.bg_engine.addButton(self.radio_engine_offline)
        if self._engine == "local":
            self.radio_engine_offline.setChecked(True)
        else:
            self.radio_engine_groq.setChecked(True)

        cards = QHBoxLayout()
        cards.setSpacing(SPACE_LG)
        card_groq = self._build_engine_choice_card(
            self.radio_engine_groq,
            "Groq (needs API key)",
            "Cloud transcription. Fast setup, no model download.",
        )
        card_offline = self._build_engine_choice_card(
            self.radio_engine_offline,
            "Offline (download a model)",
            "Runs on this computer. No API key needed.",
        )
        cards.addWidget(card_groq, 1)
        cards.addWidget(card_offline, 1)
        layout.addLayout(cards)
        layout.addStretch()

        self.radio_engine_groq.toggled.connect(self._on_engine_selected)
        return page

    def _build_engine_choice_card(self, radio, title: str, description: str) -> QFrame:
        card = QFrame()
        card.setObjectName("SurfaceCard")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(SPACE_XL, SPACE_LG, SPACE_XL, SPACE_LG)
        card_layout.setSpacing(SPACE_SM)

        radio.setText(title)
        radio.setCursor(Qt.CursorShape.PointingHandCursor)
        radio.setStyleSheet(f"""
            QRadioButton {{
                color: {TEXT_PRIMARY};
                font-size: {FONT_SIZE_SECTION}px;
                font-weight: 600;
                spacing: {SPACE_SM}px;
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                background-color: {DARK_CARD};
                border: 1px solid {DARK_CARD_BORDER};
                border-radius: {RADIUS_MD}px;
            }}
            QRadioButton::indicator:checked {{
                background-color: {PRIMARY_BLUE};
                border-color: {PRIMARY_BLUE};
            }}
        """)
        card_layout.addWidget(radio)

        desc = QLabel(description)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: {FONT_SIZE_SMALL}px; color: {TEXT_SECONDARY};")
        card_layout.addWidget(desc)
        card_layout.addStretch()
        return card

    def _on_engine_selected(self, _checked: bool = False):
        self._engine = "local" if self.radio_engine_offline.isChecked() else "groq"
        if self._engine == "local":
            try:
                get_install_controller().ensure_installed()
            except Exception:
                pass
        self._update_step_state()

    # --------------------------------------------------------------------------
    # Step 3b: Offline Model Selection
    # --------------------------------------------------------------------------
    def _offline_model_entry(self) -> dict:
        for entry in self._catalog:
            if entry["id"] == self._offline_selected_id:
                return entry
        return self._catalog[0] if self._catalog else {
            "id": "small", "name": "Small", "size": "~250 MB", "notes": ""
        }

    def _build_step_offline(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(SPACE_XXL + SPACE_SM, SPACE_XXL + SPACE_XS, SPACE_XXL + SPACE_SM, SPACE_XXL)
        layout.setSpacing(SPACE_LG)

        t = QLabel("Offline Model")
        t.setStyleSheet(f"font-size: {FONT_SIZE_TITLE}px; font-weight: 600; color: {TEXT_PRIMARY};")
        layout.addWidget(t)

        sub = QLabel("FreeFlow runs this model on your computer. Download it in Settings after setup.")
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: {FONT_SIZE_BODY}px; color: {TEXT_SECONDARY};")
        layout.addWidget(sub)

        card = QFrame()
        card.setObjectName("SurfaceCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(SPACE_XL, SPACE_LG, SPACE_XL, SPACE_LG)
        card_layout.setSpacing(SPACE_SM)

        top = QHBoxLayout()
        top.setSpacing(SPACE_SM)
        self.lbl_offline_model = QLabel("")
        self.lbl_offline_model.setStyleSheet(f"font-size: {FONT_SIZE_CARD}px; font-weight: 600; color: {TEXT_PRIMARY};")
        top.addWidget(self.lbl_offline_model)

        self.lbl_offline_badge = QLabel("Recommended")
        self.lbl_offline_badge.setObjectName("BadgeRecommended")
        top.addWidget(self.lbl_offline_badge)
        top.addStretch()

        self.lbl_offline_size = QLabel("")
        self.lbl_offline_size.setStyleSheet(f"font-size: {FONT_SIZE_BODY}px; color: {TEXT_SECONDARY};")
        top.addWidget(self.lbl_offline_size)
        card_layout.addLayout(top)

        self.lbl_offline_note = QLabel("")
        self.lbl_offline_note.setObjectName("HelperText")
        self.lbl_offline_note.setWordWrap(True)
        card_layout.addWidget(self.lbl_offline_note)

        self.lbl_offline_reason = QLabel("")
        self.lbl_offline_reason.setObjectName("MutedText")
        self.lbl_offline_reason.setWordWrap(True)
        card_layout.addWidget(self.lbl_offline_reason)

        card_layout.addSpacing(SPACE_SM)
        lbl_pick = QLabel("Model")
        lbl_pick.setStyleSheet(f"font-size: {FONT_SIZE_BODY}px; font-weight: 500; color: {TEXT_PRIMARY};")
        card_layout.addWidget(lbl_pick)

        self.combo_offline_model = QComboBox()
        for entry in self._catalog:
            label = entry["name"]
            if entry.get("size"):
                label = f"{label} ({entry['size']})"
            self.combo_offline_model.addItem(label, entry["id"])
        idx = self.combo_offline_model.findData(self._offline_selected_id)
        if idx >= 0:
            self.combo_offline_model.setCurrentIndex(idx)
        self.combo_offline_model.currentIndexChanged.connect(self._on_offline_model_changed)
        card_layout.addWidget(self.combo_offline_model)

        try:
            from ui.settings import EngineInstallStatusBar
            self.install_status = EngineInstallStatusBar(get_install_controller(), self)
            card_layout.addWidget(self.install_status)
        except Exception:
            self.install_status = None

        layout.addWidget(card)
        layout.addStretch()
        self._refresh_offline_labels()
        return page

    def _refresh_offline_labels(self):
        entry = self._offline_model_entry()
        self.lbl_offline_model.setText(entry.get("name") or entry.get("id") or "")
        self.lbl_offline_size.setText(entry.get("size", ""))
        self.lbl_offline_note.setText(entry.get("notes", ""))
        self.lbl_offline_note.setVisible(bool(entry.get("notes")))
        is_recommended = entry.get("id") == self._recommended_id
        self.lbl_offline_badge.setVisible(is_recommended)
        if is_recommended:
            self.lbl_offline_reason.setText(self._recommended_reason)
        else:
            rec_entry = next((m for m in self._catalog if m["id"] == self._recommended_id), None)
            rec_name = rec_entry.get("name") if rec_entry else self._recommended_id
            if self._recommended_reason:
                self.lbl_offline_reason.setText(f"{rec_name} is recommended. {self._recommended_reason}")
            else:
                self.lbl_offline_reason.setText(f"{rec_name} is recommended.")
        self.lbl_offline_reason.setVisible(bool(self.lbl_offline_reason.text()))

    def _on_offline_model_changed(self, idx: int):
        model_id = self.combo_offline_model.itemData(idx)
        if model_id:
            self._offline_selected_id = str(model_id)
            self._refresh_offline_labels()

    def _refresh_summary_engine(self):
        if not hasattr(self, "lbl_summary_engine"):
            return
        if self._engine == "local":
            entry = self._offline_model_entry()
            self.lbl_summary_engine.setText(f"Offline ({entry.get('name', self._offline_selected_id)})")
        else:
            self.lbl_summary_engine.setText("Groq Whisper Large v3")

    # --------------------------------------------------------------------------
    # Step 1: Welcome & Architectural Overview
    # --------------------------------------------------------------------------
    def _build_step_welcome(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 24)
        layout.setSpacing(18)

        # Brand Logo Mark Header
        logo_lbl = QLabel()
        logo_path = Path(__file__).resolve().parent.parent / "assets" / "icon.png"
        if logo_path.exists():
            logo_lbl.setPixmap(QIcon(str(logo_path)).pixmap(48, 48))
            layout.addWidget(logo_lbl)

        # Title
        plat_title = "macOS" if is_macos() else ("Windows" if is_windows() else "Linux")
        t = QLabel(f"Voice-to-Text Dictation, Built for {plat_title}")
        t.setStyleSheet(f"font-size: 22px; font-weight: 600; color: {TEXT_PRIMARY};")
        layout.addWidget(t)

        sub = QLabel(
            "Voice dictation utility for Linux. Press your global shortcut, speak into your microphone, "
            "and FreeFlow types the transcription directly into your active window."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 13px; color: {TEXT_SECONDARY}; line-height: 1.5;")
        layout.addWidget(sub)

        # Comparison / Feature 2x2 Grid
        grid_frame = QFrame()
        grid_frame.setObjectName("SurfaceCard")
        grid_layout = QVBoxLayout(grid_frame)
        grid_layout.setContentsMargins(20, 16, 20, 16)
        grid_layout.setSpacing(14)

        row1 = QHBoxLayout()
        row1.setSpacing(24)
        c1 = self._build_feature_item(
            "Low Latency",
            "Transcribes spoken audio via Groq Whisper Large v3, returning text in hundreds of milliseconds."
        )
        if is_macos():
            inj_desc = "Injects text straight into your cursor across any Mac application via native accessibility paste."
        elif is_windows():
            inj_desc = "Injects text straight into your cursor in any application or terminal via native Windows input hooks."
        else:
            inj_desc = "Injects text straight into your cursor across Wayland (wl-clipboard/wtype) and X11 (xclip/xdotool)."

        c2 = self._build_feature_item(
            "Universal Cursor Injection",
            inj_desc
        )
        row1.addWidget(c1)
        row1.addWidget(c2)
        grid_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(24)
        c3 = self._build_feature_item(
            "Minimal Resource Usage",
            "Cloud inference offloads processing from your CPU and battery, keeping the desktop client fast and lightweight."
        )
        c4 = self._build_feature_item(
            "Local & Private",
            f"Transcripts are saved locally on your device in {get_history_file()}. Audio is not retained after transcription."
        )
        row2.addWidget(c3)
        row2.addWidget(c4)
        grid_layout.addLayout(row2)

        layout.addWidget(grid_frame)
        layout.addStretch()
        return page

    def _build_feature_item(self, heading: str, body: str) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(4)

        h = QLabel(heading)
        h.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {PRIMARY_BLUE};")
        l.addWidget(h)

        b = QLabel(body)
        b.setWordWrap(True)
        b.setStyleSheet(f"font-size: 12px; color: {TEXT_SECONDARY}; line-height: 1.4;")
        l.addWidget(b)
        return w

    # --------------------------------------------------------------------------
    # Step 2: Speech Engine & Groq API Key
    # --------------------------------------------------------------------------
    def _build_step_engine(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 24)
        layout.setSpacing(18)

        t = QLabel("Connect Speech Engine")
        t.setStyleSheet(f"font-size: 22px; font-weight: 600; color: {TEXT_PRIMARY};")
        layout.addWidget(t)

        sub = QLabel(
            "FreeFlow uses Groq Cloud's Whisper Large v3 engine for speech-to-text. "
            "Groq provides free developer keys with generous rate limits and requires no credit card."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 13px; color: {TEXT_SECONDARY}; line-height: 1.5;")
        layout.addWidget(sub)

        # External Link Banner Card
        link_card = QFrame()
        link_card.setObjectName("SurfaceCard")
        lc_layout = QHBoxLayout(link_card)
        lc_layout.setContentsMargins(20, 16, 20, 16)
        lc_layout.setSpacing(14)

        text_side = QVBoxLayout()
        text_side.setSpacing(3)
        l_title = QLabel("Need a Free Groq API Key?")
        l_title.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT_PRIMARY};")
        l_desc = QLabel("Sign in to the Groq Console and generate a free API key in 30 seconds.")
        l_desc.setStyleSheet(f"font-size: 12px; color: {TEXT_SECONDARY};")
        text_side.addWidget(l_title)
        text_side.addWidget(l_desc)
        lc_layout.addLayout(text_side)

        lc_layout.addStretch()

        btn_open_console = QPushButton("Open Groq Console")
        btn_open_console.setObjectName("GhostAction")
        btn_open_console.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open_console.clicked.connect(self._open_groq_console)
        lc_layout.addWidget(btn_open_console)
        layout.addWidget(link_card)

        # Key Input Card
        input_card = QFrame()
        input_card.setObjectName("SurfaceCard")
        ic_layout = QVBoxLayout(input_card)
        ic_layout.setContentsMargins(20, 16, 20, 16)
        ic_layout.setSpacing(12)

        lbl_input = QLabel("Enter your Groq API Key:")
        lbl_input.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {TEXT_PRIMARY};")
        ic_layout.addWidget(lbl_input)

        row_key = QHBoxLayout()
        row_key.setSpacing(8)

        self.input_api_key = QLineEdit()
        self.input_api_key.setPlaceholderText("gsk_...")
        self.input_api_key.setText(self.config.groq_api_key)
        self.input_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_api_key.setFixedHeight(36)
        row_key.addWidget(self.input_api_key)

        btn_toggle_eye = QPushButton("Show")
        btn_toggle_eye.setObjectName("GhostAction")
        btn_toggle_eye.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_toggle_eye.clicked.connect(self._toggle_key_visibility)
        row_key.addWidget(btn_toggle_eye)

        self.btn_test_key = QPushButton("Test Connection")
        self.btn_test_key.setObjectName("PrimaryAction")
        self.btn_test_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_key.clicked.connect(self._test_groq_key)
        row_key.addWidget(self.btn_test_key)
        ic_layout.addLayout(row_key)

        # Real-time feedback status label
        self.lbl_key_status = QLabel("")
        self.lbl_key_status.setStyleSheet("font-size: 12px; margin-top: 2px;")
        ic_layout.addWidget(self.lbl_key_status)

        layout.addWidget(input_card)
        layout.addStretch()
        return page

    def _open_groq_console(self):
        url = "https://console.groq.com/keys"
        QDesktopServices.openUrl(QUrl(url))

    def _toggle_key_visibility(self):
        if self.input_api_key.echoMode() == QLineEdit.EchoMode.Password:
            self.input_api_key.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.input_api_key.setEchoMode(QLineEdit.EchoMode.Password)

    def _test_groq_key(self):
        key = self.input_api_key.text().strip()
        if not key:
            self.lbl_key_status.setText("Please enter an API key first.")
            self.lbl_key_status.setStyleSheet(f"color: {ACCENT_RED}; font-size: 12px;")
            return

        self.btn_test_key.setEnabled(False)
        self.btn_test_key.setText("Testing...")
        self.lbl_key_status.setText("Connecting to Groq API...")
        self.lbl_key_status.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        QApplication.processEvents()

        try:
            svc = GroqService(key)
            ok, msg = svc.test_connection()
            if ok:
                self.lbl_key_status.setText("Connected successfully. Whisper Large v3 is active.")
                self.lbl_key_status.setStyleSheet(f"color: {ACCENT_GREEN}; font-weight: 500; font-size: 12px;")
            else:
                self.lbl_key_status.setText(f"Connection failed: {msg}")
                self.lbl_key_status.setStyleSheet(f"color: {ACCENT_RED}; font-size: 12px;")
        finally:
            self.btn_test_key.setEnabled(True)
            self.btn_test_key.setText("Test Connection")

    # --------------------------------------------------------------------------
    # Step 3: Dictation Shortcut & Behavior
    # --------------------------------------------------------------------------
    def _build_step_shortcut(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 24)
        layout.setSpacing(18)

        t = QLabel("Choose Your Dictation Shortcut")
        t.setStyleSheet(f"font-size: 22px; font-weight: 600; color: {TEXT_PRIMARY};")
        layout.addWidget(t)

        sub = QLabel(
            "This keyboard shortcut works system-wide. Whenever pressed, FreeFlow listens to your microphone "
            "and automatically pastes the transcribed text into your active app."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 13px; color: {TEXT_SECONDARY}; line-height: 1.5;")
        layout.addWidget(sub)

        # Shortcut Recorder Card
        hk_card = QFrame()
        hk_card.setObjectName("SurfaceCard")
        hk_layout = QVBoxLayout(hk_card)
        hk_layout.setContentsMargins(20, 16, 20, 16)
        hk_layout.setSpacing(12)

        lbl_hk = QLabel("Global Keyboard Shortcut:")
        lbl_hk.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT_PRIMARY};")
        hk_layout.addWidget(lbl_hk)

        self.shortcut_widget = ShortcutRecorderWidget(
            modifier=self.config.hotkey_modifier,
            key=self.config.hotkey_key,
            parent=self
        )
        hk_layout.addWidget(self.shortcut_widget)
        layout.addWidget(hk_card)

        # Dictation Behavior Mode Card
        mode_card = QFrame()
        mode_card.setObjectName("SurfaceCard")
        mc_layout = QVBoxLayout(mode_card)
        mc_layout.setContentsMargins(20, 16, 20, 16)
        mc_layout.setSpacing(10)

        lbl_mode = QLabel("Interaction Behavior:")
        lbl_mode.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT_PRIMARY};")
        mc_layout.addWidget(lbl_mode)

        self.radio_toggle = QRadioButton("Toggle Mode (Recommended)")
        self.radio_toggle.setChecked(self.config.hotkey_mode != "hold")
        t_sub = QLabel("Tap your shortcut once to start speaking. Tap again to stop and paste.")
        t_sub.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px; margin-left: 24px; margin-bottom: 6px;")

        self.radio_hold = QRadioButton("Hold-to-Talk (Push to Talk)")
        self.radio_hold.setChecked(self.config.hotkey_mode == "hold")
        h_sub = QLabel("Hold down the shortcut while speaking. Release the keys to finish.")
        h_sub.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px; margin-left: 24px; margin-bottom: 6px;")

        self.bg_mode = QButtonGroup(self)
        self.bg_mode.addButton(self.radio_toggle)
        self.bg_mode.addButton(self.radio_hold)

        mc_layout.addWidget(self.radio_toggle)
        mc_layout.addWidget(t_sub)
        mc_layout.addWidget(self.radio_hold)
        mc_layout.addWidget(h_sub)

        mc_layout.addSpacing(6)
        self.chk_show_hud = QCheckBox("Show floating HUD capsule during recording")
        self.chk_show_hud.setChecked(self.config.show_hud)
        mc_layout.addWidget(self.chk_show_hud)

        layout.addWidget(mode_card)
        layout.addStretch()
        return page

    # --------------------------------------------------------------------------
    # Step 4: Preferences & Completion
    # --------------------------------------------------------------------------
    def _build_step_finish(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 24)
        layout.setSpacing(18)

        t = QLabel("Ready to Flow")
        t.setStyleSheet(f"font-size: 22px; font-weight: 600; color: {TEXT_PRIMARY};")
        layout.addWidget(t)

        sub = QLabel("Configure how FreeFlow runs in the background of your desktop environment:")
        sub.setStyleSheet(f"font-size: 13px; color: {TEXT_SECONDARY};")
        layout.addWidget(sub)

        # Options Card
        pref_card = QFrame()
        pref_card.setObjectName("SurfaceCard")
        pc_layout = QVBoxLayout(pref_card)
        pc_layout.setContentsMargins(20, 16, 20, 16)
        pc_layout.setSpacing(12)

        self.chk_autostart = QCheckBox("Start FreeFlow automatically on system login (recommended)")
        self.chk_autostart.setChecked(self.config.autostart)
        pc_layout.addWidget(self.chk_autostart)

        self.chk_start_minimized = QCheckBox("Start minimized to system tray on boot")
        self.chk_start_minimized.setChecked(self.config.start_minimized)
        pc_layout.addWidget(self.chk_start_minimized)

        self.chk_close_to_tray = QCheckBox("Closing window hides to system tray (keeps listening for shortcut)")
        self.chk_close_to_tray.setChecked(self.config.close_to_tray)
        pc_layout.addWidget(self.chk_close_to_tray)

        layout.addWidget(pref_card)

        # Summary Pill Card
        summary_card = QFrame()
        summary_card.setObjectName("SurfaceCard")
        sc_layout = QHBoxLayout(summary_card)
        sc_layout.setContentsMargins(20, 16, 20, 16)
        sc_layout.setSpacing(24)

        s1 = QVBoxLayout()
        s1_lbl = QLabel("Speech engine")
        s1_lbl.setStyleSheet(f"font-size: 11px; font-weight: 500; color: {TEXT_TERTIARY};")
        s1.addWidget(s1_lbl)
        self.lbl_summary_engine = QLabel("Groq Whisper Large v3")
        self.lbl_summary_engine.setStyleSheet(f"font-size: {FONT_SIZE_BODY}px; font-weight: 600; color: {TEXT_PRIMARY};")
        s1.addWidget(self.lbl_summary_engine)
        sc_layout.addLayout(s1)

        s2 = QVBoxLayout()
        s2_lbl = QLabel("Global shortcut")
        s2_lbl.setStyleSheet(f"font-size: 11px; font-weight: 500; color: {TEXT_TERTIARY};")
        s2.addWidget(s2_lbl)
        self.lbl_summary_hk = QLabel(self.config.get_display_hotkey())
        self.lbl_summary_hk.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {PRIMARY_BLUE};")
        s2.addWidget(self.lbl_summary_hk)
        sc_layout.addLayout(s2)

        s3 = QVBoxLayout()
        s3_lbl = QLabel("Storage")
        s3_lbl.setStyleSheet(f"font-size: 11px; font-weight: 500; color: {TEXT_TERTIARY};")
        s3.addWidget(s3_lbl)
        s3_val = QLabel("Local & Private")
        s3_val.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT_PRIMARY};")
        s3.addWidget(s3_val)
        sc_layout.addLayout(s3)

        layout.addWidget(summary_card)
        layout.addStretch()
        return page
