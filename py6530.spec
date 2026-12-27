# -*- mode: python ; coding: utf-8 -*-
import sys
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

# Sceglie l'icona giusta in base al sistema su cui stai compilando
if sys.platform == 'win32':
    icon_file = 'ui/logo.ico'
elif sys.platform == 'darwin':
    icon_file = 'ui/logo.icns'
else:
    icon_file = 'ui/logo.png'

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('ui/*.svg', 'ui'),
        ('ui/*.png', 'ui'),
        ('ui/*.ico', 'ui'),
        ('ui/*.icns', 'ui'),
    ],
    hiddenimports=collect_submodules('asyncssh'),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='py6530',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # Nasconde il terminale
    icon=icon_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='py6530',
)

# Crea il pacchetto .app se compilato su macOS
if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='py6530.app',
        icon=icon_file,
        bundle_identifier='com.berrfred.py6530',
    )

