# PyInstaller spec for the ak820ctl command-line tool (Windows/macOS single-file build).
# Build locally with:  pyinstaller ak820ctl.spec
#
# The GUI (ak820-gui.py) is Linux-only (GTK4/libadwaita) and is intentionally NOT frozen
# here. The Linux Bluetooth path imports dbus lazily; it is excluded so the frozen CLI
# builds cleanly on platforms without dbus.

a = Analysis(
    ['ak820ctl.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=['hid'],
    hookspath=[],
    runtime_hooks=[],
    excludes=['gi', 'gi.repository', 'cairo', 'dbus', 'tkinter', 'PIL', 'numpy'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ak820ctl',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
