# -*- mode: python ; coding: utf-8 -*-
import os
import re
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

# PyInstaller does not define __file__ inside specs. SPECPATH is the spec folder.
SPEC_DIR = os.path.abspath(SPECPATH if 'SPECPATH' in globals() else os.getcwd())
PROJECT_ROOT = os.path.abspath(os.path.join(SPEC_DIR, '..'))


def spec_path(*parts):
    return os.path.join(PROJECT_ROOT, *parts)


def read_version():
    try:
        text = open(spec_path('core', 'version.py'), encoding='utf-8').read()
        match = re.search(r'APP_VERSION\s*=\s*["\']([^"\']+)["\']', text)
        if match:
            return match.group(1)
    except Exception:
        pass
    return '1.3.1'


APP_VERSION = read_version()

# Collect assets and the GPU worker script (launched as a separate file).
datas = [
    ('../assets', 'assets'),
    ('../core/maxwell_worker.py', 'core'),
]

# Hidden imports tailored per platform
hiddenimports = [
    'PyQt6',
    'PyQt6.QtCore',
    'PyQt6.QtGui',
    'PyQt6.QtWidgets',
    'PyQt6.QtNetwork',
    'pynput',
    'pynput.keyboard',
    'sounddevice',
    'numpy',
    'scipy',
    'scipy.io.wavfile',
    'groq',
    'dotenv',
    'pyperclip',
    'pyautogui',
    'plyer',
    'core.engine_installer',
    'core.cuda_support',
    'core.maxwell_worker',
    'core.platform',
]

if sys.platform.startswith('linux'):
    hiddenimports.extend([
        'pynput.keyboard._xorg',
        'pynput.keyboard._uinput',
        'evdev',
        'evdev.ecodes',
    ])
elif sys.platform == 'win32':
    hiddenimports.extend([
        'pynput.keyboard._win32',
        'pynput.mouse._win32',
        'plyer.platforms.win.notification',
    ])
elif sys.platform == 'darwin':
    hiddenimports.extend([
        'pynput.keyboard._darwin',
        'pynput.mouse._darwin',
        'plyer.platforms.macosx.notification',
    ])

a = Analysis(
    ['../app.py'],
    pathex=['..'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'pandas', 'IPython'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe_icon = None
if sys.platform.startswith('win'):
    exe_icon = '../assets/icon.ico'
elif sys.platform == 'darwin':
    icns = spec_path('assets', 'icon.icns')
    exe_icon = icns if os.path.isfile(icns) else spec_path('assets', 'icon.png')

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='freeflow',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=exe_icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='freeflow',
)

# On macOS, generate native FreeFlow.app bundle
if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='FreeFlow.app',
        icon=exe_icon if exe_icon and exe_icon.endswith('.icns') else spec_path('assets', 'icon.png'),
        bundle_identifier='com.bheeshamks.freeflow',
        info_plist={
            'CFBundleName': 'FreeFlow',
            'CFBundleDisplayName': 'FreeFlow',
            'CFBundleIdentifier': 'com.bheeshamks.freeflow',
            'CFBundleVersion': APP_VERSION,
            'CFBundleShortVersionString': APP_VERSION,
            'NSMicrophoneUsageDescription': 'FreeFlow requires microphone access for voice dictation.',
            'NSAppleEventsUsageDescription': 'FreeFlow requires accessibility control to type transcribed text into active applications.',
            'NSHighResolutionCapable': True,
        }
    )
