"""
FreeFlow Universal Design System & Theme Tokens
Synchronized with FreeFlow Pocket (Android) design language.
Aesthetic: Pitch Black (#000000) Obsidian Glass, Electric Flow Azure (#5AB4FF),
Emerald (#00E676), and Vivid Violet (#D500F9).
"""

# ==============================================================================
# 1. Color Palette Tokens (Matched to FreeFlow Pocket)
# ==============================================================================
DARK_BACKGROUND = "#000000"          # Pitch-black true dark background
DARK_SURFACE = "#0E0E12"             # Obsidian surface elevation (sidebars, panels, dialog headers)
DARK_CARD = "#18181C"                # Card frames, content containers, inputs, table cells
DARK_CARD_HOVER = "#222228"          # Interactive card hover background
DARK_CARD_BORDER = "#26262E"         # Hairline subtle border (1px)
DARK_CARD_BORDER_HOVER = "#3B3B48"   # Focused/hovered border highlight

# Brand Accent Colors
PRIMARY_BLUE = "#5AB4FF"             # FreeFlow Signature Electric Azure (Primary)
PRIMARY_BLUE_GLOW = "rgba(90, 180, 255, 0.20)"
PRIMARY_GRADIENT_START = "#32FFE4"   # Electric Cyan (from Logo)
PRIMARY_GRADIENT_END = "#0072DA"     # Flow Azure (from Logo)

ACCENT_GREEN = "#00E676"             # Active recording / Success confirmation
ACCENT_GREEN_BG = "#062B1F"          # Emerald card surface
ACCENT_GREEN_BORDER = "#00E676"

ACCENT_VIOLET = "#D500F9"            # AI formatting & Whisper processing
ACCENT_VIOLET_BG = "#2B0B30"
ACCENT_VIOLET_BORDER = "#D500F9"

ACCENT_GOLD = "#FFD600"              # Notice / Warning / Cooldown
ACCENT_RED = "#FF5252"               # Error / Diagnostic alert
ACCENT_RED_BG = "#2B0F13"
ACCENT_RED_BORDER = "#FF5252"

# Interactive State Surfaces
PRIMARY_BLUE_HOVER = "#7EC5FF"
PRIMARY_BLUE_PRESSED = "#3B9FFF"
PRIMARY_BLUE_BG = "#162438"          # Tinted azure surface for selected states and badges
INPUT_FOCUS_BG = "#1C1C22"
ACCENT_GREEN_HOVER = "#0B3D2C"
ACCENT_RED_HOVER = "#261114"
ACCENT_RED_TEXT = "#FECACA"
ACCENT_GREEN_TEXT = "#A7F3D0"
PROGRESS_TRACK = DARK_CARD_BORDER
PROGRESS_FILL = PRIMARY_BLUE
PROGRESS_HEIGHT = 6

# Typography Colors
TEXT_PRIMARY = "#FFFFFF"             # Crisp high-contrast headline & body text
TEXT_SECONDARY = "#9E9EA8"           # Muted secondary text & subheadings
TEXT_TERTIARY = "#686874"            # Helper captions, labels & disabled indicators

# ==============================================================================
# 2. Spacing, Radius & Type Scale Tokens (4px grid)
# ==============================================================================
SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 12
SPACE_LG = 16
SPACE_XL = 20
SPACE_XXL = 24

RADIUS_SM = 4
RADIUS_MD = 8
RADIUS_LG = 12
RADIUS_PILL = 16

FONT_SIZE_TITLE = 22
FONT_SIZE_CARD = 16
FONT_SIZE_SECTION = 14
FONT_SIZE_BODY = 13
FONT_SIZE_SMALL = 12
FONT_SIZE_MICRO = 11
FONT_SIZE_BADGE = 10

# Font Family Definitions
FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Inter', 'Ubuntu', sans-serif"
FONT_MONO = "'JetBrains Mono', 'Ubuntu Mono', 'Consolas', monospace"


def get_application_stylesheet() -> str:
    """Return unified Qt stylesheet for FreeFlow desktop application."""
    return f"""
        QMainWindow, QWidget#AppCanvas {{
            background-color: {DARK_BACKGROUND};
            color: {TEXT_PRIMARY};
            font-family: {FONT_SANS};
        }}
        QWidget#Sidebar {{
            background-color: {DARK_SURFACE};
            border-right: 1px solid {DARK_CARD_BORDER};
        }}
        QWidget#ContentCanvas {{
            background-color: {DARK_BACKGROUND};
        }}
        /* Clean Obsidian Scroll Areas */
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QScrollArea > QWidget > QWidget {{
            background: transparent;
        }}
        /* Elegant Obsidian Card Panels */
        QFrame#SurfaceCard, QFrame[surface="true"], QFrame.CardFrame {{
            background-color: {DARK_CARD};
            border: 1px solid {DARK_CARD_BORDER};
            border-radius: 12px;
        }}
        QFrame#SurfaceCard:hover {{
            border-color: {DARK_CARD_BORDER_HOVER};
        }}
        /* Tabs and Group Boxes (Preferences dialog) */
        QTabWidget::pane {{
            border: 1px solid {DARK_CARD_BORDER};
            border-radius: {RADIUS_LG}px;
            background-color: {DARK_BACKGROUND};
            top: -1px;
        }}
        QTabBar::tab {{
            background-color: transparent;
            color: {TEXT_SECONDARY};
            border: none;
            border-bottom: 2px solid transparent;
            padding: 8px 14px;
            font-size: {FONT_SIZE_SMALL}px;
            font-weight: 500;
        }}
        QTabBar::tab:selected {{
            color: {PRIMARY_BLUE};
            border-bottom: 2px solid {PRIMARY_BLUE};
        }}
        QTabBar::tab:hover {{
            color: {TEXT_PRIMARY};
        }}
        QGroupBox {{
            background-color: {DARK_CARD};
            border: 1px solid {DARK_CARD_BORDER};
            border-radius: {RADIUS_LG}px;
            margin-top: {SPACE_MD}px;
            padding: {SPACE_LG}px {SPACE_MD}px {SPACE_MD}px {SPACE_MD}px;
            font-size: {FONT_SIZE_BODY}px;
            font-weight: 600;
            color: {TEXT_PRIMARY};
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            subcontrol-position: top left;
            left: 14px;
            padding: 0 6px;
        }}
        /* Recovery & Alert Surfaces */
        QFrame#RecoveryCard {{
            background-color: {ACCENT_GREEN_BG};
            border: 1px solid {DARK_CARD_BORDER};
            border-left: 3px solid {ACCENT_GREEN};
            border-radius: 10px;
        }}
        /* Primary Buttons */
        QPushButton#PrimaryAction, QPushButton[variant="primary"], QPushButton.PrimaryBtn {{
            background-color: {PRIMARY_BLUE};
            color: #000000;
            border: 1px solid {PRIMARY_BLUE};
            border-radius: 8px;
            padding: 8px 18px;
            font-size: 13px;
            font-weight: 600;
        }}
        QPushButton#PrimaryAction:hover, QPushButton[variant="primary"]:hover, QPushButton.PrimaryBtn:hover {{
            background-color: {PRIMARY_BLUE_HOVER};
            border-color: {PRIMARY_BLUE_HOVER};
            color: #000000;
        }}
        QPushButton#PrimaryAction:pressed, QPushButton[variant="primary"]:pressed, QPushButton.PrimaryBtn:pressed {{
            background-color: {PRIMARY_BLUE_PRESSED};
            border-color: {PRIMARY_BLUE_PRESSED};
        }}
        /* Secondary & Ghost Buttons */
        QPushButton#GhostAction, QPushButton[variant="ghost"], QPushButton.SecondaryBtn {{
            background-color: {DARK_CARD};
            color: {TEXT_PRIMARY};
            border: 1px solid {DARK_CARD_BORDER};
            border-radius: 8px;
            padding: 8px 16px;
            font-size: 13px;
            font-weight: 500;
        }}
        QPushButton#GhostAction:hover, QPushButton[variant="ghost"]:hover, QPushButton.SecondaryBtn:hover {{
            background-color: {DARK_CARD_HOVER};
            border-color: {DARK_CARD_BORDER_HOVER};
            color: #ffffff;
        }}
        QPushButton#GhostAction:pressed, QPushButton[variant="ghost"]:pressed, QPushButton.SecondaryBtn:pressed {{
            background-color: {DARK_SURFACE};
        }}
        QPushButton#DangerAction {{
            background-color: {DARK_CARD};
            color: {ACCENT_RED};
            border: 1px solid {DARK_CARD_BORDER};
            border-radius: {RADIUS_MD}px;
            padding: 8px 16px;
            font-size: {FONT_SIZE_BODY}px;
            font-weight: 600;
        }}
        QPushButton#DangerAction:hover {{
            background-color: {ACCENT_RED_HOVER};
            border-color: {ACCENT_RED};
            color: {TEXT_PRIMARY};
        }}
        QPushButton:disabled {{
            color: {TEXT_TERTIARY};
            background-color: {DARK_CARD};
            border-color: {DARK_CARD_BORDER};
        }}
        /* Tactile Keycaps */
        QLabel.Keycap {{
            background-color: {DARK_CARD};
            color: {PRIMARY_BLUE};
            border: 1px solid {DARK_CARD_BORDER};
            border-bottom: 2px solid {DARK_CARD_BORDER_HOVER};
            border-radius: 4px;
            padding: 4px 8px;
            font-size: 11px;
            font-weight: 600;
            font-family: {FONT_MONO};
        }}
        /* Form inputs */
        QLineEdit, QTextEdit, QComboBox, QSpinBox {{
            background-color: {DARK_CARD};
            color: {TEXT_PRIMARY};
            border: 1px solid {DARK_CARD_BORDER};
            border-radius: {RADIUS_MD}px;
            padding: 8px 12px;
            font-size: {FONT_SIZE_BODY}px;
            selection-background-color: {PRIMARY_BLUE};
            selection-color: #000000;
        }}
        QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
            border: 1px solid {PRIMARY_BLUE};
            background-color: {INPUT_FOCUS_BG};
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
        QScrollBar:vertical {{
            border: none;
            background: {DARK_BACKGROUND};
            width: 6px;
        }}
        QScrollBar::handle:vertical {{
            background: {DARK_CARD_BORDER};
            border-radius: 3px;
            min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {DARK_CARD_BORDER_HOVER};
        }}
        QToolTip {{
            background-color: {DARK_CARD};
            color: {TEXT_PRIMARY};
            border: 1px solid {DARK_CARD_BORDER};
            border-radius: 6px;
            padding: 4px 8px;
            font-size: {FONT_SIZE_SMALL}px;
        }}
        /* Engine, Model Manager & Helpers */
        QLabel#SectionTitle {{
            font-size: {FONT_SIZE_SECTION}px;
            font-weight: 600;
            color: {TEXT_PRIMARY};
        }}
        QLabel#ModelName {{
            font-size: {FONT_SIZE_BODY}px;
            font-weight: 600;
            color: {TEXT_PRIMARY};
        }}
        QLabel#FieldLabel {{
            font-size: {FONT_SIZE_BODY}px;
            font-weight: 500;
            color: {TEXT_PRIMARY};
        }}
        QLabel#HelperText {{
            font-size: {FONT_SIZE_SMALL}px;
            color: {TEXT_SECONDARY};
        }}
        QLabel#MutedText {{
            font-size: {FONT_SIZE_MICRO}px;
            color: {TEXT_TERTIARY};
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
        QLabel#StatusMuted {{
            font-size: {FONT_SIZE_SMALL}px;
            color: {TEXT_TERTIARY};
        }}
        QLabel#StatusActive {{
            font-size: {FONT_SIZE_SMALL}px;
            color: {PRIMARY_BLUE};
            font-weight: 500;
        }}
        QLabel#StatusReady {{
            font-size: {FONT_SIZE_SMALL}px;
            color: {ACCENT_GREEN};
            font-weight: 500;
        }}
        QLabel#StatusSelected {{
            font-size: {FONT_SIZE_SMALL}px;
            color: {PRIMARY_BLUE};
            font-weight: 600;
        }}
        QLabel#StatusError {{
            font-size: {FONT_SIZE_SMALL}px;
            color: {ACCENT_RED};
        }}
        QFrame#ModelRow {{
            background-color: {DARK_CARD};
            border: 1px solid {DARK_CARD_BORDER};
            border-radius: {RADIUS_MD}px;
        }}
        QFrame#ModelRow[selected="true"] {{
            border-color: {PRIMARY_BLUE};
        }}
        QProgressBar#ModelProgress {{
            background-color: {PROGRESS_TRACK};
            border: none;
            border-radius: 3px;
            min-height: {PROGRESS_HEIGHT}px;
            max-height: {PROGRESS_HEIGHT}px;
        }}
        QProgressBar#ModelProgress::chunk {{
            background-color: {PROGRESS_FILL};
            border-radius: 3px;
        }}
    """
